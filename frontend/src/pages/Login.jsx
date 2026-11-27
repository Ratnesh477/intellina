import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function Login() {
  const [mode, setMode] = useState("login"); // "login" | "signup"
  const [email, setEmail] = useState("student@demo.com");
  const [password, setPassword] = useState("demo123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { login, signup } = useAuth();
  const navigate = useNavigate();

  const handleModeSwitch = (nextMode) => {
    setMode(nextMode);
    setError("");
    if (nextMode === "signup" && email === "student@demo.com") {
      setEmail("");
      setPassword("");
    } else if (nextMode === "login" && !email) {
      setEmail("student@demo.com");
      setPassword("demo123");
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (mode === "signup") {
        await signup(email, password);
      } else {
        await login(email, password);
      }
      navigate("/upload");
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          (mode === "signup" ? "Could not create account." : "Login failed. Check your credentials.")
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50">
      <div className="w-full max-w-sm bg-white rounded-xl shadow-sm border border-slate-200 p-8">
        <h1 className="text-2xl font-semibold text-slate-900 mb-1">GapFinder AI</h1>
        <p className="text-slate-500 text-sm mb-5">Your personal diagnostic study assistant</p>

        <div className="grid grid-cols-2 gap-1 bg-slate-100 rounded-lg p-1 mb-5">
          <button
            type="button"
            onClick={() => handleModeSwitch("login")}
            className={`text-sm font-medium py-1.5 rounded-md transition ${
              mode === "login" ? "bg-white text-slate-900 shadow-xs" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            Sign in
          </button>
          <button
            type="button"
            onClick={() => handleModeSwitch("signup")}
            className={`text-sm font-medium py-1.5 rounded-md transition ${
              mode === "signup" ? "bg-white text-slate-900 shadow-xs" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            Create account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              required
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={mode === "signup" ? 4 : undefined}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              required
            />
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-indigo-600 text-white font-medium py-2 hover:bg-indigo-700 transition disabled:opacity-50"
          >
            {loading
              ? mode === "signup"
                ? "Creating account…"
                : "Signing in…"
              : mode === "signup"
                ? "Create account"
                : "Sign in"}
          </button>
        </form>

        {mode === "login" && (
          <p className="text-xs text-slate-400 mt-6 text-center">
            Demo credentials are pre-filled: student@demo.com / demo123
          </p>
        )}
      </div>
    </div>
  );
}
