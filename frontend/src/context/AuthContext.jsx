import { createContext, useContext, useState, useCallback } from "react";
import api from "../api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(localStorage.getItem("token"));
  const [userName, setUserName] = useState(localStorage.getItem("userName") || "");

  const login = useCallback(async (email, password) => {
    const form = new URLSearchParams();
    form.append("username", email);
    form.append("password", password);
    const res = await api.post("/auth/login", form, {
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
    });
    localStorage.setItem("token", res.data.access_token);
    localStorage.setItem("userName", res.data.name || email);
    setToken(res.data.access_token);
    setUserName(res.data.name || email);
  }, []);

  const signup = useCallback(async (email, password) => {
    const res = await api.post("/auth/signup", { email, password });
    localStorage.setItem("token", res.data.access_token);
    localStorage.setItem("userName", res.data.name || email);
    setToken(res.data.access_token);
    setUserName(res.data.name || email);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem("token");
    localStorage.removeItem("userName");
    setToken(null);
    setUserName("");
  }, []);

  return (
    <AuthContext.Provider value={{ token, userName, login, signup, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
