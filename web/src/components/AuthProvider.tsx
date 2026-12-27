"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { Session, User } from "@supabase/supabase-js";
import { apiFetch } from "@/lib/api";
import { isSupabaseConfigured, supabase } from "@/lib/supabase";

export interface ProfileData {
  id: string;
  supabase_uid: string | null;
  email: string;
  full_name: string;
  phone: string | null;
  role: string;
  is_active: boolean;
  auth_source: string;
  created_at: string;
}

interface AuthContextValue {
  supabaseReady: boolean;
  loading: boolean;
  user: User | null;
  session: Session | null;
  token: string | null;
  profile: ProfileData | null;
  refreshProfile: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<{ error: string | null }>;
  signUp: (
    email: string,
    password: string,
    fullName: string,
    phone?: string
  ) => Promise<{ error: string | null; needsConfirmation?: boolean }>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  supabaseReady: false,
  loading: true,
  user: null,
  session: null,
  token: null,
  profile: null,
  refreshProfile: async () => {},
  signIn: async () => ({ error: "Auth not initialized" }),
  signUp: async () => ({ error: "Auth not initialized" }),
  signOut: async () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [loading, setLoading] = useState(true);

  const loadProfile = useCallback(async (accessToken: string | null) => {
    if (!accessToken) {
      setProfile(null);
      return;
    }
    try {
      const data = await apiFetch<ProfileData>("/api/auth/me", { token: accessToken });
      setProfile(data);
    } catch {
      // Backend JWT may be unconfigured or token expired — do not fabricate profile
      setProfile(null);
    }
  }, []);

  useEffect(() => {
    if (!supabase) {
      setLoading(false);
      return;
    }

    let mounted = true;
    supabase.auth.getSession().then(({ data }) => {
      if (!mounted) return;
      setSession(data.session);
      loadProfile(data.session?.access_token || null).finally(() => {
        if (mounted) setLoading(false);
      });
    });

    const { data: sub } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      loadProfile(nextSession?.access_token || null);
    });

    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, [loadProfile]);

  const signIn = useCallback(async (email: string, password: string) => {
    if (!supabase) {
      return {
        error:
          "Supabase Auth is not configured. Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY to web/.env.local.",
      };
    }
    const { data, error } = await supabase.auth.signInWithPassword({
      email: email.trim().toLowerCase(),
      password,
    });
    if (error) return { error: error.message };
    setSession(data.session);
    await loadProfile(data.session?.access_token || null);
    return { error: null };
  }, [loadProfile]);

  const signUp = useCallback(
    async (email: string, password: string, fullName: string, phone?: string) => {
      if (!supabase) {
        return {
          error:
            "Supabase Auth is not configured. Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY to web/.env.local.",
        };
      }
      const { data, error } = await supabase.auth.signUp({
        email: email.trim().toLowerCase(),
        password,
        options: {
          data: { full_name: fullName.trim(), phone: phone?.trim() || null },
        },
      });
      if (error) return { error: error.message };
      if (data.session) {
        setSession(data.session);
        await loadProfile(data.session.access_token);
      }
      return { error: null, needsConfirmation: !data.session };
    },
    [loadProfile]
  );

  const signOut = useCallback(async () => {
    if (supabase) {
      if (session?.access_token) {
        apiFetch("/api/auth/logout", {
          method: "POST",
          token: session.access_token,
        }).catch(() => {});
      }
      await supabase.auth.signOut();
    }
    setSession(null);
    setProfile(null);
  }, [session]);

  const refreshProfile = useCallback(async () => {
    await loadProfile(session?.access_token || null);
  }, [loadProfile, session]);

  return (
    <AuthContext.Provider
      value={{
        supabaseReady: isSupabaseConfigured,
        loading,
        user: session?.user || null,
        session,
        token: session?.access_token || null,
        profile,
        refreshProfile,
        signIn,
        signUp,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
