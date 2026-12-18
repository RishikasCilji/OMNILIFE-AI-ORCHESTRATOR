import { Routes, Route, Navigate } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";

import Login from "./pages/Login.jsx";
import Register from "./pages/Register.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Profile from "./pages/Profile.jsx";
import Banking from "./pages/Banking.jsx";
import Lending from "./pages/Lending.jsx";
import Investment from "./pages/Investment.jsx";
import Insurance from "./pages/Insurance.jsx";
import Schemes from "./pages/Schemes.jsx";
import Documents from "./pages/Documents.jsx";
import Recommendations from "./pages/Recommendations.jsx";
import ReviewQueue from "./pages/ReviewQueue.jsx";
import Notifications from "./pages/Notifications.jsx";
import Audit from "./pages/Audit.jsx";
import Consent from "./pages/Consent.jsx";
import Settings from "./pages/Settings.jsx";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />

      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/banking" element={<Banking />} />
        <Route path="/lending" element={<Lending />} />
        <Route path="/investments" element={<Investment />} />
        <Route path="/insurance" element={<Insurance />} />
        <Route path="/schemes" element={<Schemes />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/recommendations" element={<Recommendations />} />
        <Route
          path="/review"
          element={
            <ProtectedRoute roles={["reviewer", "admin"]}>
              <ReviewQueue />
            </ProtectedRoute>
          }
        />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/consent" element={<Consent />} />
        <Route path="/settings" element={<Settings />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
