import "bootstrap/dist/css/bootstrap.min.css";
import "./App.css";
import "./css/chat.css";
import Routes from "./Routes";

/**
 * GlyGen Chatbot App component.
 */
export default function App({ config }) {
  return <Routes config={config} />;
}
