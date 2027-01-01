import LogoutIcon from "@mui/icons-material/Logout";
import MenuIcon from "@mui/icons-material/Menu";
import PersonIcon from "@mui/icons-material/Person";
import PrintIcon from "@mui/icons-material/Print";
import { Button } from "react-bootstrap";
import chatbotData from "../../data/json/chatbotData.json";
import Tip from "../chat/Tip";

/**
 * The page title in the middle, in all modes. On small screens a button on the left opens the
 * chats (`onMenu`); in login mode the signed-in user is on the left. Print and, in login mode,
 * Sign out are on the right.
 */
export default function TitleBar({ user, onSignOut, onMenu, onPrint, canPrint }) {
  return (
    <div className="gg-title-bar">
      <div className="gg-title-left">
        {onMenu && (
          <Button className="gg-btn-outline d-lg-none" aria-label="Your chats" onClick={onMenu}>
            <MenuIcon fontSize="small" />
          </Button>
        )}
        {onSignOut && (
          <Tip text={`Signed in as @${user.username}`} placement="bottom-start">
            <span className="gg-user">
              <PersonIcon fontSize="small" /> {user.first_name} {user.last_name}{" "}
              <span className="gg-username">@{user.username}</span>
            </span>
          </Tip>
        )}
      </div>
      <h1 className="gg-title">{chatbotData.title}</h1>
      <div className="gg-title-right">
        <Tip text="Print this chat or save it as a PDF">
          <span className="gg-tip-anchor">
            <button
              type="button"
              className="gg-text-button"
              aria-label="Print chat"
              disabled={!canPrint}
              onClick={onPrint}
            >
              <PrintIcon fontSize="small" /> <span className="gg-button-label">PRINT</span>
            </button>
          </span>
        </Tip>
        {onSignOut && (
          <Tip text="Sign out">
            <button type="button" className="gg-text-button" aria-label="Sign out" onClick={onSignOut}>
              <LogoutIcon fontSize="small" /> <span className="gg-button-label">SIGN OUT</span>
            </button>
          </Tip>
        )}
      </div>
    </div>
  );
}
