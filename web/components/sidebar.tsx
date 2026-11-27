"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Film } from "lucide-react";
import { fetchHealth } from "@/lib/api";
import { navItems } from "@/lib/nav";

type Backend_State = "checking" | "online" | "offline";

const BACKEND_POLL_MS = 15_000;

const Backend_Label: Record<Backend_State, string> = {
  checking: "Checking backend…",
  online: "Backend connected",
  offline: "Backend offline",
};

const Backend_Dot: Record<Backend_State, string> = {
  checking: "bg-zinc-500",
  online: "bg-emerald-500",
  offline: "bg-amber-500",
};

function useBackend_State(): Backend_State {
  const [Backend_Status, setBackend_Status] = useState<Backend_State>("checking");

  useEffect(() => {
    let Probe_Cancelled = false;
    const Probe_Run = async () => {
      const Health_Result = await fetchHealth();
      if (Probe_Cancelled) return;
      const Is_Online = Health_Result.ok && Health_Result.data.status === "ok";
      setBackend_Status(Is_Online ? "online" : "offline");
    };
    void Probe_Run();
    const Poll_Timer = setInterval(() => void Probe_Run(), BACKEND_POLL_MS);
    return () => {
      Probe_Cancelled = true;
      clearInterval(Poll_Timer);
    };
  }, []);

  return Backend_Status;
}

function isActive(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  return pathname.startsWith(href);
}

export function Sidebar() {
  const pathname = usePathname();
  const Backend_Status = useBackend_State();

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-zinc-800 bg-zinc-950">
      <div className="flex items-center gap-3 border-b border-zinc-800 px-5 py-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-violet-600/20 ring-1 ring-violet-500/40">
          <Film className="h-5 w-5 text-violet-400" />
        </div>
        <div>
          <p className="text-sm font-semibold text-zinc-100">Ai-Video</p>
          <p className="text-xs text-zinc-500">Production dashboard</p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4">
        {navItems.map((item) => {
          const active = isActive(pathname, item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                active
                  ? "bg-violet-600/15 text-violet-200 ring-1 ring-violet-500/30"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" />
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-zinc-800 px-5 py-4">
        <p className="text-xs text-zinc-500">Python discovery engine</p>
        <p className="mt-1 flex items-center gap-2 text-xs font-medium text-zinc-400">
          <span className={`h-2 w-2 rounded-full ${Backend_Dot[Backend_Status]}`} />
          {Backend_Label[Backend_Status]}
        </p>
      </div>
    </aside>
  );
}
