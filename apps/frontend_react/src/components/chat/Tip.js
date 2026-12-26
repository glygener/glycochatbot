import Tooltip from "@mui/material/Tooltip";
import { useState } from "react";

const DISTANCE = 14; // pixels between a button and its tooltip

/**
 * The tooltip of all buttons, in GlyGen's style. The button needs its own aria-label. A button that
 * can be disabled goes in a <span className="gg-tip-anchor">: disabled buttons get no mouse events.
 * open: keeps the tooltip on the screen, also without the mouse.
 * gap: extra space in pixels between the button and the tooltip, if it is where placement says.
 */
export default function Tip({ text, placement = "bottom", open = false, gap = 0, children }) {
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
      slotProps={{
        // The distance is in the offset. As a margin it changes the size of the tooltip with its side:
        // where it just fits, it would jump between two sides without end.
        tooltip: { style: { margin: 0 } },
        popper: {
          style: { zIndex: 3002 }, // above the widget on phones
          modifiers: [
            { name: "offset", options: { offset: ({ placement: side }) => [0, side === placement ? DISTANCE + gap : DISTANCE] } },
            // no room at the right: below or above, not over the list
            ...(placement === "right"
              ? [{ name: "flip", options: { fallbackPlacements: ["bottom-start", "top-start"] } }]
              : []),
          ],
        },
      }}
    >
      {children}
    </Tooltip>
  );
}
