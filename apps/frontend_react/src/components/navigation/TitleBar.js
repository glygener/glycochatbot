import LogoutIcon from "@mui/icons-material/Logout";
import MenuIcon from "@mui/icons-material/Menu";
import PersonIcon from "@mui/icons-material/Person";
import { Button } from "react-bootstrap";
import chatbotData from "../../data/json/chatbotData.json";

/**
 * The page title in the middle, in all modes. On small screens a button on the left opens the
 * chats (`onMenu`); in login mode the signed-in user is on the left and Log out on the right.
 */
export default function TitleBar({ user, onSignOut, onMenu }) {
  return (
    <div className="gg-title-bar">
      <div className="gg-title-left">
        {onMenu && (
          <Button className="gg-btn-outline d-lg-none" aria-label="Your chats" onClick={onMenu}>
            <MenuIcon fontSize="small" />
          </Button>
        )}
        {onSignOut && (
          <span className="gg-user" title={`Signed in as @${user.username}`}>
            <PersonIcon fontSize="small" /> {user.first_name} {user.last_name}{" "}
            <span className="gg-username">@{user.username}</span>
          </span>
        )}
      </div>
      <h1 className="gg-title">{chatbotData.title}</h1>
      {onSignOut && (
        <button type="button" className="gg-text-button" onClick={onSignOut}>
          <LogoutIcon fontSize="small" /> LOG OUT
        </button>
      )}
    </div>
  );
}
