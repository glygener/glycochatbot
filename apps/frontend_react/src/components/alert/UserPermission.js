import { Dialog } from "@mui/material";
import { useId } from "react";
import { Button } from "react-bootstrap";

/** Asks the user to confirm something; same look as UserPermission in glygen-frontend. */
export default function UserPermission({ userPermission, title, message, okText = "OK", setOpen }) {
  const id = useId();
  return (
    <Dialog
      open={userPermission}
      classes={{ paper: "alert-dialog", root: "alert-dialog-root" }}
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-message`}
      disableScrollLock
      onClose={() => setOpen(false)}
    >
      <h5 id={`${id}-title`} className="alert-dialog-title">
        {title}
      </h5>
      <div className="alert-dialog-content">
        <div id={`${id}-message`} className="alert-dialog-content-text">
          {message}
        </div>
        <div className="alert-dialog-buttons">
          <Button className="gg-btn-outline" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button className="gg-btn-outline" onClick={() => setOpen(true)}>
            {okText}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
