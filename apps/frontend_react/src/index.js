import ReactDOM from "react-dom/client";
import { BrowserRouter as Router } from "react-router-dom";
import App from "./App";
import "./index.css";
import { loadConfig } from "./data/config";

/**
 * Entry point of the GlyGen Chatbot. Renders the App.
 */
loadConfig().then((config) => {
  ReactDOM.createRoot(document.getElementById("root")).render(
    <Router>
      <App config={config} />
    </Router>
  );
});
