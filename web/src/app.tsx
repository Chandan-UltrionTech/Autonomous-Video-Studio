import { BrowserRouter } from "react-router-dom";
import { StudioProviders } from "./app/providers";
import { AppRoutes } from "./app/AppRoutes";

export function StudioApp() {
  return (
    <BrowserRouter>
      <StudioProviders>
        <AppRoutes />
      </StudioProviders>
    </BrowserRouter>
  );
}

export default StudioApp;
