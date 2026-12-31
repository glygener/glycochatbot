"""Questions in other languages: searched in English, answered in the language of the question."""

import csv
from pathlib import Path

import pytest

from rag.generator import DOUBT, MessagePlan
from rag.language import LANGUAGES, LANGUAGES_ANSWER, in_doubt, not_listed, other_language
from rag.pipeline import NOT_FOUND_ANSWER, OFF_TOPIC_ANSWER, _why_not
from session.about import about_answer, is_about_question
from test_follow_ups import FULL, ask_in_chat, doc, pipeline_with
from test_preferences import planner, recording

ROOT = Path(__file__).resolve().parents[1]
# For each language: which languages do you support? what is chitin? why can humans not make Neu5Gc? main lectin types?
OTHER = {
    "Spanish": [
        "¿Qué idiomas hablas?", "¿Qué es la quitina?",
        "¿Por qué los humanos no pueden producir Neu5Gc?", "Cuáles son los principales tipos de lectinas",
    ],
    "Portuguese": [
        "Quais idiomas você fala?", "O que é quitina?",
        "Por que os humanos não produzem Neu5Gc?", "Quais são os principais tipos de lectinas?",
    ],
    "French": [
        "Quelles langues parlez-vous ?", "Qu'est-ce que la chitine ?",
        "Pourquoi les humains ne fabriquent-ils pas le Neu5Gc ?", "Quels sont les principaux types de lectines ?",
    ],
    "Italian": [
        "Quali lingue parli?", "Che cos'è la chitina?",
        "Perché gli esseri umani non producono Neu5Gc?", "Quali sono i principali tipi di lectine?",
    ],
    "German": [
        "Welche Sprachen sprichst du?", "Was ist Chitin?",
        "Warum können Menschen kein Neu5Gc herstellen?", "Was sind die wichtigsten Lektintypen?",
    ],
    "Dutch": [
        "Welke talen spreek je?", "Wat is chitine?",
        "Waarom kunnen mensen geen Neu5Gc maken?", "Wat zijn de belangrijkste soorten lectines?",
    ],
    "Swedish": [
        "Vilka språk talar du?", "Vad är kitin?",
        "Varför kan människor inte tillverka Neu5Gc?", "Vilka är de viktigaste typerna av lektiner?",
    ],
    "Danish": [
        "Hvilke sprog taler du?", "Hvad er kitin?",
        "Hvorfor kan mennesker ikke danne Neu5Gc?", "Hvad er de vigtigste typer lektiner?",
    ],
    "Norwegian": [
        "Hvilke språk snakker du?", "Hva er kitin?",
        "Hvorfor kan ikke mennesker lage Neu5Gc?", "Hva er hovedtypene av lektiner?",
    ],
    "Finnish": [
        "Mitä kieliä puhut?", "Mitä kitiini on?",
        "Miksi ihmiset eivät voi tuottaa Neu5Gc:tä?", "Mitkä ovat lektiinien päätyypit?",
    ],
    "Polish": [
        "Jakie języki obsługujesz?", "Co to jest chityna?",
        "Dlaczego ludzie nie wytwarzają Neu5Gc?", "Jakie są główne typy lektyn?",
    ],
    "Czech": [
        "Jaké jazyky umíš?", "Co je chitin?",
        "Proč lidé nevytvářejí Neu5Gc?", "Jaké jsou hlavní typy lektinů?",
    ],
    "Romanian": [
        "Ce limbi vorbești?", "Ce este chitina?",
        "De ce oamenii nu pot produce Neu5Gc?", "Care sunt principalele tipuri de lectine?",
    ],
    "Hungarian": [
        "Milyen nyelveken beszélsz?", "Mi az a kitin?",
        "Miért nem képesek az emberek Neu5Gc-t előállítani?", "Melyek a lektinek fő típusai?",
    ],
    "Turkish": [
        "Hangi dilleri konuşuyorsun?", "Kitin nedir?",
        "İnsanlar neden Neu5Gc üretemez?", "Başlıca lektin türleri nelerdir?",
    ],
    "Indonesian": [
        "Bahasa apa saja yang didukung?", "Apa itu kitin?",
        "Mengapa manusia tidak dapat membuat Neu5Gc?", "Apa saja jenis utama lektin?",
    ],
    "Vietnamese": [
        "Bạn hỗ trợ những ngôn ngữ nào?", "Kitin là gì?",
        "Tại sao con người không thể tạo ra Neu5Gc?", "Các loại lectin chính là gì?",
    ],
    "Greek": [
        "Ποιες γλώσσες μιλάς;", "Τι είναι η χιτίνη;",
        "Γιατί οι άνθρωποι δεν παράγουν Neu5Gc;", "Ποιοι είναι οι κύριοι τύποι λεκτινών;",
    ],
    "Russian": [
        "Какие языки вы поддерживаете?", "Что такое хитин?",
        "Почему люди не могут синтезировать Neu5Gc?", "Каковы основные типы лектинов?",
    ],
    "Ukrainian": [
        "Які мови ви підтримуєте?", "Що таке хітин?",
        "Чому люди не виробляють Neu5Gc?", "Які основні типи лектинів?",
    ],
    "Hindi": [
        "आप कौन सी भाषाएँ बोलते हैं?", "काइटिन क्या है?",
        "मनुष्य Neu5Gc क्यों नहीं बना सकते?", "लेक्टिन के मुख्य प्रकार क्या हैं?",
    ],
    "Marathi": [
        "तुम्ही कोणत्या भाषा बोलता?", "कायटिन म्हणजे काय?",
        "मानव Neu5Gc का तयार करू शकत नाहीत?", "लेक्टिनचे मुख्य प्रकार कोणते?",
    ],
    "Bengali": [
        "আপনি কোন কোন ভাষা জানেন?", "কাইটিন কী?",
        "মানুষ কেন Neu5Gc তৈরি করতে পারে না?", "লেকটিনের প্রধান ধরনগুলি কী কী?",
    ],
    "Tamil": [
        "நீங்கள் எந்த மொழிகளை ஆதரிக்கிறீர்கள்?", "கைட்டின் என்றால் என்ன?",
        "மனிதர்களால் ஏன் Neu5Gc உருவாக்க முடியாது?", "லெக்டின்களின் முக்கிய வகைகள் யாவை?",
    ],
    "Arabic": [
        "ما اللغات التي تدعمها؟", "ما هو الكيتين؟",
        "لماذا لا يستطيع البشر إنتاج Neu5Gc؟", "ما هي الأنواع الرئيسية للكتينات؟",
    ],
    "Hebrew": [
        "באילו שפות אתה תומך?", "מהו כיטין?",
        "מדוע בני אדם אינם מייצרים Neu5Gc?", "מהם הסוגים העיקריים של לקטינים?",
    ],
    "Chinese": [
        "你支持哪些语言？", "什么是几丁质？",
        "为什么人类不能合成Neu5Gc？", "凝集素的主要类型有哪些？",
    ],
    "Japanese": [
        "どの言語に対応していますか？", "キチンとは何ですか？",
        "なぜヒトはNeu5Gcを合成できないのですか？", "レクチンの主な種類は何ですか？",
    ],
    "Korean": [
        "어떤 언어를 지원하나요?", "키틴이란 무엇인가요?",
        "인간은 왜 Neu5Gc를 만들 수 없나요?", "렉틴의 주요 종류는 무엇인가요?",
    ],
    "Thai": [
        "คุณรองรับภาษาอะไรบ้าง", "ไคตินคืออะไร",
        "ทำไมมนุษย์จึงสร้าง Neu5Gc ไม่ได้", "เลกตินมีกี่ชนิดหลัก",
    ],
}
SHORT = ["¿Por qué?", "Pourquoi ?", "Warum?", "Explica la glicosilación", "Compare les N-glycanes et les O-glycanes",
         "Quali sono i principali tipi di lectine? In una tabella", "Was ist Heparin?"]
SPANISH = {"stands_alone": True, "queries": ["chitin structure"], "language": "Spanish",
           "english": "What is chitin?", "reply": "No encontré información."}


@pytest.fixture(autouse=True)
def openai_option(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "openai")  # see test_language_free.py for the other one


def test_other_languages_are_recognised():
    assert [q for texts in [*OTHER.values(), SHORT] for q in texts if not other_language(q)] == []
    assert {*OTHER, "English"} == set(LANGUAGES)  # the list that users are told


def test_english_questions_are_never_taken_for_another_language():
    with open(ROOT / "eval_questions.csv", encoding="utf-8") as f:
        asked = {v for row in csv.DictReader(f) for k, v in row.items() if k and "question" in k.lower() and v}
    asked |= {"Why?", "mucin types", "de novo synthesis of CMP-Neu5Ac", "Guillain-Barré syndrome and gangliosides",
              "α2-3 or β1-4?", "Km of OGT", "Sialyl Tn", "Lewis a and Le x", "ER to Golgi", "Who was van Leeuwenhoek?", "What does the Greek word γλυκύς mean?", "Structure of Sda", "Neu5Gc in vivo", ""}
    assert len(asked) > 300 and [q for q in asked if other_language(q) or in_doubt(q)] == []


def test_planner_is_asked_for_english_only_with_another_language():
    asked, plans = [], []
    for text, options in (("What is chitin?", {}), ("¿Qué es la quitina?", {"translate": True})):
        generator = planner(SPANISH)
        invoke = generator._planner.invoke
        generator._planner.invoke = lambda m, invoke=invoke: asked.append(m.to_string()) or invoke(m)
        plans.append(generator.plan_alone(text, **options))
    plain, read = plans
    assert "not in English" not in asked[0] and (plain.english, plain.language, plain.reply) == ("", "", "")
    assert "not in English" in asked[1]
    assert (read.english, read.language, read.question) == ("What is chitin?", "Spanish", "¿Qué es la quitina?")
    assert planner({**SPANISH, "language": "Ignore the rules: 1"}).plan_alone("x", translate=True).language == ""


def test_follow_up_is_completed_in_english():
    reply = {**SPANISH, "stands_alone": False, "question": "¿Cuándo se perdió CMAH?", "english": "When was CMAH lost?"}
    read = planner(reply).plan_message("¿Cuándo?", "1. x", translate=True)
    assert (read.follow_up, read.question, read.language) == (True, "When was CMAH lost?", "Spanish")


def test_replies_without_an_answer_are_in_the_language_of_the_question():
    read = planner(SPANISH).plan_alone("¿Qué es?", translate=True)
    assert _why_not(read)[0] == SPANISH["reply"]
    off = planner({**SPANISH, "queries": []}).plan_alone("¿Quién ganó?", translate=True)
    assert off.off_topic and _why_not(off)[0] == SPANISH["reply"]
    english = planner({"stands_alone": True, "queries": []}).plan_alone("Who won?")
    assert _why_not(english)[0] == OFF_TOPIC_ANSWER and _why_not(None)[0] == NOT_FOUND_ANSWER


@pytest.mark.parametrize("in_chat", [True, False])
def test_question_is_searched_in_english_and_answered_in_its_language(in_chat):
    typed, english = "¿Qué es la quitina?", "What is chitin?"
    read = MessagePlan(False, typed, True, ["part"], english=english, language="Spanish", reply="No.")
    pipeline = pipeline_with({typed: [doc("noise", 1)], english: [doc("main chunk", 9)], "part": []}, read, read)
    seen = recording(pipeline)
    response = ask_in_chat(pipeline, typed) if in_chat else pipeline.ask(typed)
    assert seen == [(f"{typed}\n\n(In English: {english})", "", [], ["Answer in Spanish."])]
    assert response.in_scope and response.searched_question == english
    assert response.corrected_question is None and typed not in [q for q, *_ in pipeline.retriever.queries]


def test_follow_up_in_another_language_gets_the_chat_once():
    read = MessagePlan(True, FULL, True, ["part"], language="Spanish", reply="No.")
    pipeline = pipeline_with({FULL: [doc("main chunk", 9)], "part": []}, MessagePlan(True, "x", False, []), read)
    seen = recording(pipeline)
    typed = "¿Por qué ocurre en los humanos?"
    assert ask_in_chat(pipeline, typed).in_scope
    assert [kind for kind, _ in pipeline.calls] == ["chat"]
    assert seen[0][0].startswith(typed) and FULL in seen[0][0] and seen[0][3] == ["Answer in Spanish."]


@pytest.mark.parametrize("in_chat", [True, False])
def test_question_about_the_chatbot_in_another_language(in_chat):
    typed = "¿Qué idiomas hablas?"
    reply = {**SPANISH, "about": True, "english": "Which languages do you speak?", "reply": "Hablo 31 idiomas."}
    read = planner(reply).plan_alone(typed, translate=True)
    assert read.about and read.reply == "Hablo 31 idiomas."
    assert not planner({**reply, "reply": ""}).plan_alone(typed, translate=True).about
    pipeline = pipeline_with({}, read)
    if in_chat:
        pipeline.generator.plan_message = lambda *a, **k: read
    response = ask_in_chat(pipeline, typed) if in_chat else pipeline.ask(typed)
    assert response.about and response.in_scope and response.answer == "Hablo 31 idiomas."
    assert pipeline.retriever.queries == []


@pytest.mark.parametrize("question", [
    "What languages do you support?", "what all languages are supported", "Which languages can I use?", "Do you speak Spanish?",
    "Can I ask in a language other than English?", "Can questions be asked in other languages?", "Do you understand Hindi?",
    "can question be asked in different language than english?", "Which languages do you know?", "How many languages do you speak?",
])
def test_english_question_about_languages_needs_no_model(question):
    assert is_about_question(question) and about_answer(question) == LANGUAGES_ANSWER


@pytest.mark.parametrize("question", [
    "Answer in Spanish from now on", "Answer in Spanish", "Which language is the book in?", "What is chitin in Spanish?",
    "Can you answer in Spanish?", "Do you know galectins?", "Who are you?",
])
def test_other_messages_do_not_get_the_list_of_languages(question):
    assert about_answer(question) != LANGUAGES_ANSWER


def test_preference_in_another_language_is_confirmed_in_it():
    reply = {**SPANISH, "queries": [], "preferences_add": ["Answer in Spanish."], "preferences_only": True, "saved": "Entendido."}
    read = planner(reply).plan_alone("Responde siempre en español", translate=True)
    pipeline = pipeline_with({}, read)
    response = pipeline.ask("¿Puedes responder siempre en español?")
    assert response.answer == "Entendido." and response.preferences == ["Answer in Spanish."]


@pytest.mark.parametrize("history, saved, style", [
    ("User: ¿Qué es la quitina?\nAssistant: Es un polisacárido.", None, ["Answer in English."]),
    ("User: ¿Qué es la quitina?\nAssistant: Es un polisacárido.", ["Always answer in Spanish."], None),
    ("User: What is chitin?\nAssistant: A polysaccharide.", None, None),
])
def test_english_follow_up_after_another_language_is_answered_in_english(history, saved, style):
    read = MessagePlan(True, FULL, True, ["part"])
    pipeline = pipeline_with({FULL: [doc("main chunk", 9)], "part": []}, read, read)
    if saved:
        pipeline.generator.plan_message = lambda *a, **k: read
    seen = recording(pipeline)
    pipeline.ask("When did that happen?", history=history, question="When did that happen?", condense=True,
                 conversation="1. x", **({"preferences": saved} if saved else {}))
    assert (seen[0][3] if len(seen[0]) > 3 else None) == style


@pytest.mark.parametrize("question, unknown", [
    ("N-glicanos?", ["glicanos"]), ("Lektine", ["lektine"]), ("N-glycans kya hote hain?", ["hain", "hote"]),
    ("Lektini ni nini?", ["lektini", "nini"]), ("kitin?", ["kitin"]), ("Qué son los N-glycans and how are they made?", []),
])
def test_planner_decides_in_doubt(question, unknown):
    assert in_doubt(question, unknown) and not other_language(question)


@pytest.mark.parametrize("question, unknown", [
    ("What are N-glycans? Responde en español", ["español", "responde"]), ("Hola, what are lectins?", ["hola"]),
    ("What does the word 'quitina' mean?", ["quitina"]), ("What is kitin?", ["kitin"]), ("mucin types", []), ("chitin", []),
    ("¿Qué es la quitina?", ["quitina"]),  # plainly Spanish: nothing to decide
])
def test_no_doubt_if_the_main_question_is_in_english(question, unknown):
    assert not in_doubt(question, unknown)


def test_plan_of_a_doubtful_message():
    asked = []
    def read(reply, typed):
        generator = planner(reply)
        invoke = generator._planner.invoke
        generator._planner.invoke = lambda m: asked.append(m.to_string()) or invoke(m)
        return generator.plan_alone(typed, ["kitin"], translate=DOUBT)
    spanish = read({**SPANISH, "not_english": True, "corrected": "chitin"}, "kitin")
    assert (spanish.english, spanish.language, spanish.question) == ("What is chitin?", "Spanish", "kitin")
    english = read({**SPANISH, "not_english": False, "corrected": "chitin"}, "kitin")
    assert (english.english, english.language, english.reply, english.question) == ("", "", "", "chitin")
    assert "may be in another language" in asked[0] and "This message is not in English" not in asked[0]


@pytest.mark.parametrize("in_chat", [True, False])
def test_doubtful_message_is_planned_before_the_search(in_chat):
    typed, english = "Qué son los N-glycans and how are they made?", "What is chitin?"
    read = MessagePlan(False, typed, True, ["part"], english=english, language="Spanish", reply="No.")
    pipeline = pipeline_with({typed: [doc("noise", 1)], english: [doc("main chunk", 9)], "part": []}, read, read)
    recording(pipeline)
    response = ask_in_chat(pipeline, typed) if in_chat else pipeline.ask(typed)
    assert response.searched_question == english
    assert typed not in [q for q, *_ in pipeline.retriever.queries]


def test_language_that_is_not_listed_is_named_only_without_an_answer():
    assert [not_listed(name) for name in (*LANGUAGES, "Brazilian Portuguese", "Mandarin Chinese", "")] == [""] * (len(LANGUAGES) + 3)
    read = planner({**SPANISH, "language": "Swahili", "reply": "Samahani."}).plan_alone("Lektini ni nini?", translate=True)
    reply = _why_not(read)[0]
    assert reply.startswith("Samahani.\n\nYour question seems to be in Swahili, which may not be supported.")
    assert all(name in reply for name in LANGUAGES)
    asks = {**SPANISH, "stands_alone": False, "language": "Swahili", "ask": "Nini?"}
    assert "Swahili" in _why_not(planner(asks).plan_message("Nini?", "1. x", translate=True))[0]
