import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./hooks/useAuth";
import { AppLayout, RequireAuth } from "./layouts/AppLayout";
import { AgentsPage } from "./pages/AgentsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { EmployeeActivityPage } from "./pages/EmployeeActivityPage";
import { HistoryPage } from "./pages/HistoryPage";
import { NasActivityPage } from "./pages/NasActivityPage";
import { NasExplorerPage } from "./pages/NasExplorerPage";
import { NasFilePage } from "./pages/NasFilePage";
import { NasLocationsPage } from "./pages/NasLocationsPage";
import { LoginPage } from "./pages/LoginPage";
import { PrintersPage } from "./pages/PrintersPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettingsPage } from "./pages/SettingsPage";

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireAuth />}>
            <Route element={<AppLayout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/activity" element={<NasActivityPage />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="/history/:fileId" element={<HistoryPage />} />
              <Route path="/printers" element={<PrintersPage />} />
              <Route path="/nas" element={<NasLocationsPage />} />
              <Route path="/nas/activity" element={<NasActivityPage />} />
              <Route path="/nas/employees" element={<EmployeeActivityPage />} />
              <Route path="/nas/explore" element={<NasExplorerPage />} />
              <Route path="/nas/files/:nodeId" element={<NasFilePage />} />
              <Route path="/agents" element={<AgentsPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
