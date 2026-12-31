"""Schema updates and chat ownership on a real Postgres.

Skipped unless TEST_DATABASE_URL names an EMPTY test database: these tests delete everything
in it. Example: postgresql://test:test@127.0.0.1:5439/test
"""

import os
import uuid

import pytest

URL = os.getenv("TEST_DATABASE_URL")
if not URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

from session import db, migrate, migrations  # noqa: E402
from session.owner import ChatOwner  # noqa: E402
from session.store import SessionStore  # noqa: E402
from session.tokens import count_tokens, message_tokens  # noqa: E402
from session.users import UserStore  # noqa: E402

B1, B2 = (str(uuid.uuid4()) for _ in range(2))


def sql(text, args=()):
    with db.connect_direct() as conn:
        cursor = conn.cursor()
        cursor.execute(text, args)
        return [list(row) for row in cursor.fetchall()] if cursor.description else None


@pytest.fixture
def empty(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setattr(db, "_pool", None)
    db.init_db.cache_clear()
    sql("DROP SCHEMA public CASCADE")
    sql("CREATE SCHEMA public")
    yield
    db.get_pool().close_all()
    db.init_db.cache_clear()


TABLES = ("users", "browser_uuids", "browser_users", "chat_sessions", "messages")


def fill():
    """One signed-in and one browser chat, with a question and an answer each."""
    users, store = UserStore(), SessionStore()
    alice = users.register("alice", "A", "L")
    users.touch_browser(B1, alice.user_id)
    for owner in (ChatOwner("login", user=alice, browser_id=B1), ChatOwner("browser_history", browser_id=B1)):
        chat = store.create_session(owner).id
        store.add_message(chat, "user", "What are N-glycans?")
        store.add_message(chat, "assistant", "Sugar chains.", [{"source_id": 1}])


def contents():
    return {table: sql(f"SELECT t::text FROM {table} t ORDER BY 1") for table in TABLES}


def test_database_with_the_ten_earlier_updates_keeps_its_data(empty, capsys):
    migrate.main([])
    for number in range(1, 10):
        sql("INSERT INTO schema_migrations (version, name) VALUES (%s, 'earlier')", (number,))
    fill()
    entry, before = sql("SELECT * FROM schema_migrations WHERE version = 10"), contents()
    assert migrate.main(["--check"]) == 0
    for _ in range(2):
        capsys.readouterr()
        assert migrate.main([]) == 0
        assert "Already up to date" in capsys.readouterr().out
        assert sql("SELECT * FROM schema_migrations") == entry  # 1 to 9 are gone, 10 stays
        assert contents() == before and all(before.values())
    db.init_db()


@pytest.mark.parametrize("entries", [0, 9])
def test_database_from_before_update_10_is_left_alone(empty, entries):
    sql("CREATE TABLE users (username TEXT)")
    if entries:
        sql("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT)")
        sql("INSERT INTO schema_migrations SELECT n, 'earlier' FROM generate_series(1, 9) n")
    assert migrate.main(["--check"]) == migrate.PENDING
    with pytest.raises(migrations.SchemaError):
        db.init_db()  # the app refuses to start on the old schema
    with pytest.raises(migrations.SchemaError, match="8e267b4"):
        migrate.main([])
    assert sql("SELECT to_regclass('messages') IS NULL") == [[True]]
    if entries:
        assert sql("SELECT COUNT(*) FROM schema_migrations") == [[9]]


def test_next_update_and_one_that_fails(empty, monkeypatch):
    migrate.main([])
    fill()
    before = contents()

    def good(cursor):
        cursor.execute("CREATE TABLE extra (n INTEGER)")

    def bad(cursor):
        cursor.execute("DELETE FROM messages")
        raise RuntimeError("stop")

    steps = [*migrations.MIGRATIONS, (11, "good", good), (12, "bad", bad)]
    monkeypatch.setattr(migrations, "MIGRATIONS", steps)
    with pytest.raises(RuntimeError):
        migrations.apply_migrations(db.connect_direct)
    assert sql("SELECT version FROM schema_migrations ORDER BY 1") == [[10], [11]]
    assert contents() == before


def test_newer_database_is_left_alone(empty):
    migrate.main([])
    sql("INSERT INTO schema_migrations (version, name) VALUES (999, 'future')")
    assert migrate.main([]) == 1
    with pytest.raises(migrations.SchemaError, match="newer"):
        db.init_db()


def test_only_the_owner_can_reach_a_chat(empty):
    migrate.main([])
    users, store = UserStore(), SessionStore()
    alice, bob = users.register("alice", "A", "L"), users.register("bob", "B", "C")
    for browser, user in ((B1, alice.user_id), (B1, bob.user_id), (B2, None)):
        users.touch_browser(browser, user, browser_info="Chrome")
    users.touch_browser(B1)  # a visit without details or sign-in
    assert sql("SELECT browser_info FROM browser_uuids WHERE browser_id = %s::uuid", (B1,)) == [["Chrome"]]
    assert sql("SELECT COUNT(*) FROM browser_users") == [[2]]

    owners = [ChatOwner("login", user=alice, browser_id=B1), ChatOwner("login", user=bob, browser_id=B1),
              ChatOwner("browser_history", browser_id=B1), ChatOwner("single_chat", browser_id=B1),
              ChatOwner("browser_history", browser_id=B2)]
    chats = [store.create_session(owner).id for owner in owners]
    for i, owner in enumerate(owners):
        assert [s.id for s in store.list_sessions(owner)] == [chats[i]]
        for j, chat in enumerate(chats):
            assert (store.get_session(chat, owner) is not None) == (i == j)
            if i != j:
                assert store.delete_session(chat, owner) is False
    # Alice sees her chat from another browser too, and where it was written is recorded.
    assert store.get_session(chats[0], ChatOwner("login", user=alice, browser_id=B2))
    rows = sql("SELECT access_mode, user_id IS NULL, browser_id IS NULL FROM chat_sessions ORDER BY 1, 2")
    assert rows == [["browser_history", True, False]] * 2 + [["login", False, False]] * 2 + [
        ["single_chat", True, False]]
    assert store.delete_session(chats[2], owners[2]) and store.list_sessions(owners[2]) == []


def test_list_shows_the_latest_100_chats(empty):
    migrate.main([])
    UserStore().touch_browser(B1)
    store, owner = SessionStore(), ChatOwner("browser_history", browser_id=B1)
    chats = [store.create_session(owner).id for _ in range(105)]
    assert [s.id for s in store.list_sessions(owner)] == chats[:4:-1]  # newest first
    store.add_message(chats[0], "user", "What are N-glycans?")  # a question brings a chat back
    assert [s.id for s in store.list_sessions(owner)][:2] == [chats[0], chats[-1]]


def test_list_has_the_whole_first_question(empty):
    migrate.main([])
    UserStore().touch_browser(B1)
    store, owner = SessionStore(), ChatOwner("browser_history", browser_id=B1)
    question = "How do N-glycans differ? " * 10  # longer than the list is wide: the tooltip has it all
    for text, shown in ((question, question), ("x" * 1001, "x" * 1000 + "...")):
        store.add_message(store.create_session(owner).id, "user", text)
        assert shown in [s.preview for s in store.list_sessions(owner)]


def test_last_written_chat_is_first(empty):
    migrate.main([])
    UserStore().touch_browser(B1)
    store, owner = SessionStore(), ChatOwner("browser_history", browser_id=B1)
    first, second = (store.create_session(owner).id for _ in range(2))
    for chat in (first, second, first):
        saved = store.add_message(chat, "user", "What are N-glycans?")
    store.add_message(second, "assistant", "late answer")
    assert [s.id for s in store.list_sessions(owner)] == [first, second]
    assert saved.token_count == count_tokens("What are N-glycans?")
    assert store.get_messages(first)[0].token_count == saved.token_count
    answer = store.add_message(first, "assistant", "Sugar chains.", [{"source_id": 1}],
                               output_tokens=500, total_tokens=5500,
                               step_seconds={"search": 2.13, "total": 9.5})
    store.set_input_tokens(saved.id, 5000)
    assert answer.token_count == message_tokens("Sugar chains.", '[{"source_id": 1}]')
    assert store.get_preferences(first) == []
    store.set_preferences(first, ["Answer in 'simple' words, β too."])
    assert store.get_preferences(first) == ["Answer in 'simple' words, β too."] and store.get_preferences(second) == []
    store.set_names_topic(saved.id, False)
    store.set_searched_question(saved.id, "Why do humans not make Neu5Gc?")
    store.set_corrected_question(saved.id, "Why not Neu5Gc?")
    assert sql("SELECT content, searched_question FROM messages WHERE message_id = %s::uuid", (saved.id,)) == [
        [saved.content, "Why do humans not make Neu5Gc?"]]
    asked, answered = store.get_messages(first)[-2:]
    assert (asked.names_topic, answered.names_topic) == (False, None)
    assert (asked.question_for_model, answered.searched_question) == ("Why do humans not make Neu5Gc?", None)
    assert (asked.corrected_question, answered.corrected_question) == ("Why not Neu5Gc?", None)
    assert (asked.input_tokens, asked.output_tokens, asked.total_tokens) == (5000, None, None)
    assert (answered.input_tokens, answered.output_tokens, answered.total_tokens) == (None, 500, 5500)
    assert answered.token_count == answer.token_count
    assert sql("SELECT step_seconds, (step_seconds->>'total')::float FROM messages"
               " WHERE step_seconds IS NOT NULL") == [[{"search": 2.13, "total": 9.5}, 9.5]]
    store.add_message(first, "assistant", "No answer.", output_tokens=0, total_tokens=0, failed=True)
    assert [m.failed for m in store.get_messages(first)][-2:] == [False, True]
