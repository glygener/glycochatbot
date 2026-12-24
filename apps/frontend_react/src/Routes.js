import { Navigate, Route, Routes as Switch } from "react-router-dom";
import routeConstants from "./data/json/routeConstants.json";
import Home from "./pages/Home";
import Register from "./pages/Register";
import Widget from "./pages/Widget";

const Routes = () => {
  return (
    <Switch>
      <Route path={routeConstants.home} element={<Home />} />
      <Route path={routeConstants.register} element={<Register />} />
      {/* The chat inside the widget's frame (public/widget.js opens it). */}
      <Route path={routeConstants.widget} element={<Widget />} />
      {/* An unknown path opens the home page. */}
      <Route path="*" element={<Navigate to={routeConstants.home} replace />} />
    </Switch>
  );
};

export default Routes;
