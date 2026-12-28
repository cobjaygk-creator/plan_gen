import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { AdminRoute } from "./components/AdminRoute";
import { AppShell } from "./components/AppShell";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { VerifyResultPage } from "./pages/VerifyResultPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { MyPage } from "./pages/MyPage";
import { DashboardPage } from "./pages/DashboardPage";
import { GeneratePage } from "./pages/GeneratePage";
import { HistoryPage } from "./pages/HistoryPage";
import { AccessLogPage } from "./pages/AccessLogPage";
import { MemberManagementPage } from "./pages/MemberManagementPage";
import { EventBenchPage } from "./features/event-bench/EventBenchPage";
import { PreRegistrationPage } from "./features/preregistration/PreRegistrationPage";
import { GameSitesPage } from "./features/game-sites/GameSitesPage";
import { SentimentCheckerPage } from "./features/sentiment-checker/SentimentCheckerPage";
import { WireframePage } from "./features/wireframe/WireframePage";
import { QuickPrototypeDemoPage } from "./features/wireframe/QuickPrototypeDemoPage";
import { CollectionHistoryPage } from "./features/collection-history/CollectionHistoryPage";
import { ConfirmPage } from "./features/confirm/ConfirmPage";

// 업계동향/타사 이벤트/타사 사이트는 로그인 없이 누구나 볼 수 있다 —
// 기획서 생성/생성 이력/민심 체크기, 사전예약 조사만 관리자 계정
// 전용(AdminRoute)으로 남긴다.
function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/verify-result" element={<VerifyResultPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="event-bench" element={<EventBenchPage />} />
            <Route path="game-sites" element={<GameSitesPage />} />
            <Route path="quick-prototype" element={<QuickPrototypeDemoPage />} />
            <Route path="confirm" element={<ConfirmPage />} />
            <Route path="my-page" element={<MyPage />} />
            <Route element={<AdminRoute />}>
              <Route path="preregistrations" element={<PreRegistrationPage />} />
              <Route path="generate" element={<GeneratePage />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="sentiment-checker" element={<SentimentCheckerPage />} />
              <Route path="access-logs" element={<AccessLogPage />} />
              <Route path="members" element={<MemberManagementPage />} />
              <Route path="wireframe" element={<WireframePage />} />
              <Route path="collection-history" element={<CollectionHistoryPage />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
