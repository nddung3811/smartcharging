"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api/domain";
import { clearAccessToken, getAccessToken, setAccessToken } from "@/lib/auth/storage";
import { login as loginRequest } from "@/lib/api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (!getAccessToken()) {
      setLoading(false);
      return null;
    }
    try {
      const current = await api.me();
      setUser(current);
      return current;
    } catch {
      clearAccessToken();
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const signIn = useCallback(async (email, password) => {
    const auth = await loginRequest(email, password);
    setAccessToken(auth.access_token);
    setUser(auth.user);
    return auth.user;
  }, []);

  const signUp = useCallback(async (payload) => {
    const auth = await api.register(payload);
    setAccessToken(auth.access_token);
    setUser(auth.user);
    return auth.user;
  }, []);

  const signOut = useCallback(() => {
    clearAccessToken();
    setUser(null);
    router.replace("/login");
  }, [router]);

  const value = useMemo(
    () => ({ user, loading, signIn, signUp, signOut, refresh }),
    [user, loading, signIn, signUp, signOut, refresh],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
