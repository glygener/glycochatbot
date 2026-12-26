import AddIcon from "@mui/icons-material/Add";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import { useState } from "react";
import { Button } from "react-bootstrap";
import chatbotData from "../../data/json/chatbotData.json";
import UserPermission from "../alert/UserPermission";
import Tip from "./Tip";

const { deleteChat } = chatbotData;
const DELETE_WIDTH = 42; // the names' tooltips are to the right of the delete button, not over it or other chats

/** "New chat" and the user's (or this browser's) chats. */
export default function ChatList({ chat, onPick }) {
  const { sessions, currentId, open, newChat, remove } = chat;
  const [toDelete, setToDelete] = useState(null);
  const [asking, setAsking] = useState(false);

  return (
    <nav className="gg-chat-list" aria-label="Your chats">
      <Button
        className="gg-btn-blue w-100"
        onClick={() => {
          newChat();
          onPick?.();
        }}
      >
        <AddIcon fontSize="small" /> New chat
      </Button>
      <h2>Your chats</h2>
      {!sessions.length && <p className="gg-muted">No chats yet.</p>}
      <ul>
        {sessions.map(({ session_id: id, preview }) => (
          <li key={id} className={id === currentId ? "active" : undefined}>
            <Tip text={preview} placement="right" gap={DELETE_WIDTH}>
              <button
                type="button"
                className="gg-chat-name"
                aria-current={id === currentId || undefined}
                onClick={() => {
                  if (id !== currentId) open(id);
                  onPick?.();
                }}
              >
                {preview}
              </button>
            </Tip>
            <Tip text="Delete chat" placement="right">
              <button
                type="button"
                className="gg-chat-delete"
                aria-label={`Delete chat: ${preview}`}
                onClick={() => {
                  setToDelete({ id, preview });
                  setAsking(true);
                }}
              >
                <DeleteOutlineIcon />
              </button>
            </Tip>
          </li>
        ))}
      </ul>
      <UserPermission
        userPermission={asking}
        title={deleteChat.title}
        message={
          <>
            {deleteChat.message}
            <div className="gg-delete-name fw-bold text-break mt-2">{toDelete?.preview}</div>
          </>
        }
        okText={deleteChat.button}
        setOpen={(confirmed) => {
          setAsking(false);
          if (confirmed) remove(toDelete.id);
        }}
      />
    </nav>
  );
}
