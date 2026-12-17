import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "./contexts/ThemeContext";
import { AuthProvider } from "./contexts/AuthContext";
import { OrgProvider } from "./contexts/OrgContext";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { AppShell } from "./components/layout/AppShell";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { BriefingPage } from "./pages/BriefingPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { ClaimLedgerPage } from "./pages/ClaimLedgerPage";
import { ContradictionCourtPage } from "./pages/ContradictionCourtPage";
import { KnowledgeAnswersPage } from "./pages/KnowledgeAnswersPage";
import { BlastRadiusPage } from "./pages/BlastRadiusPage";
import { DecisionLineagePage } from "./pages/DecisionLineagePage";
import { TimeMachinePage } from "./pages/TimeMachinePage";
import { PolicySimulationLabPage } from "./pages/PolicySimulationLabPage";
import { EvidenceIntegrityPage } from "./pages/EvidenceIntegrityPage";
import { ReviewsAndFeedbackPage } from "./pages/ReviewsAndFeedbackPage";
import { KnowledgeDebtPage } from "./pages/KnowledgeDebtPage";
import { GapInterviewsPage } from "./pages/GapInterviewsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { PhasePlaceholderPage } from "./pages/PhasePlaceholderPage";
import { NAV_ITEMS } from "./lib/navigation";

const queryClient = new QueryClient();

export function App() {
  const placeholderItems = NAV_ITEMS.filter(
    (item) =>
      item.id !== "briefing" &&
      item.id !== "documents" &&
      item.id !== "claims" &&
      item.id !== "contradictions" &&
      item.id !== "answers" &&
      item.id !== "blast-radius" &&
      item.id !== "decisions" &&
      item.id !== "time-machine" &&
      item.id !== "simulations" &&
      item.id !== "evidence" &&
      item.id !== "knowledge-debt" &&
      item.id !== "gap-interviews" &&
      item.id !== "reviews" &&
      item.id !== "settings"
  );

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthProvider>
          <OrgProvider>
            <BrowserRouter>
              <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route path="/signup" element={<SignupPage />} />

                <Route
                  element={
                    <ProtectedRoute>
                      <AppShell />
                    </ProtectedRoute>
                  }
                >
                  <Route path="/" element={<BriefingPage />} />
                  <Route path="/documents" element={<DocumentsPage />} />
                  <Route path="/claims" element={<ClaimLedgerPage />} />
                  <Route path="/contradictions" element={<ContradictionCourtPage />} />
                  <Route path="/answers" element={<KnowledgeAnswersPage />} />
                  <Route path="/blast-radius" element={<BlastRadiusPage />} />
                  <Route path="/decisions" element={<DecisionLineagePage />} />
                  <Route path="/time-machine" element={<TimeMachinePage />} />
                  <Route path="/simulations" element={<PolicySimulationLabPage />} />
                  <Route path="/evidence" element={<EvidenceIntegrityPage />} />
                  <Route path="/knowledge-debt" element={<KnowledgeDebtPage />} />
                  <Route path="/gap-interviews" element={<GapInterviewsPage />} />
                  <Route path="/reviews" element={<ReviewsAndFeedbackPage />} />
                  <Route path="/settings" element={<SettingsPage />} />
                  <Route path="/accept-invite" element={<AcceptInvitePage />} />
                  {placeholderItems.map((item) => (
                    <Route
                      key={item.id}
                      path={item.path}
                      element={<PhasePlaceholderPage item={item} />}
                    />
                  ))}
                </Route>

                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </BrowserRouter>
          </OrgProvider>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

export default App;
