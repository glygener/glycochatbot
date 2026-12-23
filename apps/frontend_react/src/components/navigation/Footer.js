import logoFooter from "../../images/glygen_logos/glygen-chatbot-logoW.svg";
import {
  GRANT_DETAILS,
  GRANT_DETAILS_COMMONFUND,
  GLYGEN,
  NIGMS,
  NIH_COMMONFUND,
} from "../../envVariables";

const Out = ({ href, children }) => (
  <a href={href} target="_blank" rel="noopener noreferrer">
    {children}
  </a>
);

/** "GlyGen Chatbot" and GlyGen's funding information, across the whole bottom of the page. */
export default function Footer() {
  return (
    <footer className="gg-footer">
      <a className="gg-brand" href={GLYGEN} target="_blank" rel="noopener noreferrer">
        <img src={logoFooter} alt="GlyGen Chatbot" />
      </a>
      <p>
        GlyGen is supported and funded by the <Out href={NIGMS}>National Institute of General Medical Sciences</Out>{" "}
        under the grant # <Out href={GRANT_DETAILS}>1R24GM146616&nbsp;-&nbsp;01</Out> and the{" "}
        <Out href={NIH_COMMONFUND}>
          National Institutes of Health Office of Strategic Coordination - The Common Fund
        </Out>{" "}
        under the grant # <Out href={GRANT_DETAILS_COMMONFUND}>1OT2OD032092</Out>.
      </p>
    </footer>
  );
}
