"use client";

import { useEffect, useState } from "react";
import { Monitor, Moon, Sun } from "lucide-react";

type SchemeMode = "light dark" | "light" | "dark";

const STORAGE_KEY = "color-scheme";

function applyScheme(mode: SchemeMode) {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (meta) {
    meta.content = mode;
  }
}

export function ThemeToggle() {
  const [mode, setMode] = useState<SchemeMode>("light dark");

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        setMode(saved);
        applyScheme(saved);
      } else {
        setMode("light dark");
        applyScheme("light dark");
      }
    } catch {
      // Ignore storage access errors
    }

    const onStorage = (ev: StorageEvent) => {
      if (ev.key !== STORAGE_KEY) return;
      const next: SchemeMode =
        ev.newValue === "light" || ev.newValue === "dark" ? ev.newValue : "light dark";
      setMode(next);
      applyScheme(next);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const choose = (next: SchemeMode) => {
    setMode(next);
    applyScheme(next);
    try {
      if (next === "light dark") {
        localStorage.removeItem(STORAGE_KEY);
      } else {
        localStorage.setItem(STORAGE_KEY, next);
      }
    } catch {
      // Theme still applied even if persistence is blocked
    }
  };

  return (
    <div className="theme-toggle" role="group" aria-label="Color theme">
      <button
        type="button"
        title="System theme"
        aria-label="System theme"
        aria-pressed={mode === "light dark"}
        onClick={() => choose("light dark")}
      >
        <Monitor size={15} />
      </button>
      <button
        type="button"
        title="Light theme"
        aria-label="Light theme"
        aria-pressed={mode === "light"}
        onClick={() => choose("light")}
      >
        <Sun size={15} />
      </button>
      <button
        type="button"
        title="Dark theme"
        aria-label="Dark theme"
        aria-pressed={mode === "dark"}
        onClick={() => choose("dark")}
      >
        <Moon size={15} />
      </button>
    </div>
  );
}
