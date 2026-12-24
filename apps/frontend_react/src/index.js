import ReactDOM from "react-dom/client";
import { BrowserRouter as Router } from "react-router-dom";
import App from "./App";
import { APP_PATH } from "./envVariables";
import "./index.css";

/**
 * Entry point of the GlyGen Chatbot. Renders the App.
 */
ReactDOM.createRoot(document.getElementById("root")).render(
  <Router basename={APP_PATH}>
    <App />
  </Router>
);
