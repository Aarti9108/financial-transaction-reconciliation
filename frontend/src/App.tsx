import { useEffect, useState } from "react";
import {
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { api, checkExpiry, renew, type User } from "./api";
import { Landing, Login } from "./Public";
import { Shell } from "./Shell";
import { Dashboard, Reports } from "./Analytics";
import { Workspace, Investigation } from "./Workflow";
import { Admin } from "./Admin";
export function App() {
  const [user, setUser] = useState<User>();
  const [message, setMessage] = useState("");
  const location = useLocation();
  const go = useNavigate();
  const [unchecked, restore] = useState(true);
  const restoring = unchecked && location.pathname !== "/";
  const [logoutError, warn] = useState(false);
  useEffect(() => {
    if (!restoring) return;
    let active = true;
    renew()
      .then((u) => {
        if (active) setUser(u);
      })
      .catch(() => {})
      .finally(() => {
        if (active) restore(false);
      });
    return () => {
      active = false;
    };
  }, [restoring]);
  useEffect(() => {
    function expired() {
      setUser(undefined);
      setMessage("Session expired. Sign in again.");
    }
    window.addEventListener("expired", expired);
    document.addEventListener("visibilitychange", checkExpiry);
    return () => {
      window.removeEventListener("expired", expired);
      document.removeEventListener("visibilitychange", checkExpiry);
    };
  }, []);
  if (restoring)
    return (
      <p role="status" className="p-6">
        Checking session…
      </p>
    );
  const write = user?.role === "ADMIN" || user?.role === "ANALYST";
  const home = <Navigate to="/dashboard" replace />;
  return (
    <>
      {user && logoutError && (
        <p role="alert">
          Sign out failed. Check your connection and try again.
        </p>
      )}
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route
          path="/login"
          element={
            user ? (
              <Navigate replace to={location.state?.from || "/dashboard"} />
            ) : (
              <Login
                message={message}
                submit={async (email, password) => {
                  setMessage("");
                  try {
                    const account = await api.login(email.trim(), password);
                    setUser(account);
                  } catch (error) {
                    setMessage((error as Error).message);
                  }
                }}
              />
            )
          }
        />
        <Route
          element={
            user ? (
              <Shell
                user={user}
                logout={async () => {
                  try {
                    await api.logout();
                    warn(false);
                  } catch {
                    warn(true);
                    return;
                  }
                  setUser(undefined);
                  setMessage("");
                  go("/login", { replace: true });
                }}
              />
            ) : (
              <Navigate
                to="/login"
                replace
                state={{ from: location.pathname + location.search }}
              />
            )
          }
        >
          <Route path="/dashboard" element={<Dashboard write={write} />} />
          <Route
            path="/reconciliation"
            element={write ? <Workspace /> : home}
          />
          <Route path="/investigation" element={<Investigation />} />
          <Route
            path="/reports"
            element={<Reports key={location.search} write={write} />}
          />
          <Route
            path="/admin"
            element={user?.role === "ADMIN" ? <Admin current={user} /> : home}
          />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
