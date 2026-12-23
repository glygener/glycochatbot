import { Navigate, Route, Routes as Switch } from "react-router-dom";
import { UI_WIDGET } from "./data/config";
import routeConstants from "./data/json/routeConstants.json";
import Home from "./pages/Home";
import Register from "./pages/Register";
import Widget from "./pages/Widget";
import WidgetDemo from "./pages/WidgetDemo";

const Routes = ({ config }) => {
  const widgetOnly = config.uiMode === UI_WIDGET;
  return (
    <Switch>
      <Route path={routeConstants.home} element={widgetOnly ? <WidgetDemo /> : <Home />} />
      {!widgetOnly && <Route path={routeConstants.register} element={<Register />} />}
      {/* The chat inside the widget's frame (public/widget.js opens it). */}
      <Route path={routeConstants.widget} element={<Widget />} />
      <Route path={routeConstants.widgetDemo} element={<WidgetDemo />} />
      {/* An unknown path opens the home page. */}
      <Route path="*" element={<Navigate to={routeConstants.home} replace />} />
    </Switch>
  );
};

export default Routes;
