import Tooltip from "@mui/material/Tooltip";
import { useState } from "react";

/**
 * The tooltip of all buttons, in GlyGen's style. The button needs its own aria-label. A button that
 * can be disabled goes in a <span className="gg-tip-anchor">: disabled buttons get no mouse events.
 * open: keeps the tooltip on the screen, also without the mouse.
 */
export default function Tip({ text, placement = "bottom", open = false, children }) {
  const [hover, setHover] = useState(false);
  return (
    <Tooltip
      arrow
      classes={{ tooltip: "gg-tip" }}
      disableTouchListener
      disableInteractive // the mouse reaches what is behind the tooltip
      placement={placement}
      open={hover || open}
      onOpen={() => setHover(true)}
      onClose={() => setHover(false)}
      onMouseDown={() => setHover(false)} // not over the dialog or page that the click opens
      title={text}
      slotProps={{ popper: { style: { zIndex: 3002 } } }} // above the widget on phones
    >
      {children}
    </Tooltip>
  );
}
