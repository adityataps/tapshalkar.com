"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const links = [
  { href: "/about", label: "About" },
  { href: "/timeline", label: "Timeline" },
  { href: "https://adityataps.github.io/resume/Resume_Aditya_Tapshalkar.pdf", label: "Resume" },
  { href: "/blog", label: "Writing" },
];

export default function Nav() {
  const pathname = usePathname();

  return (
    <nav className="fixed top-0 left-0 right-0 z-50 border-b border-[#1e1e1e] bg-[#0d0d0d]/90 backdrop-blur-sm">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <Link href="/" className="shrink-0 font-mono text-xs text-[#ef4444] tracking-wide">
          <span className="sm:hidden">~/Aditya</span><span className="hidden sm:inline">~/Aditya-Tapshalkar</span>
        </Link>
        <div className="flex gap-3 sm:gap-6">
          {links.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              target={href.startsWith("https:") ? "_blank" : undefined}
              rel={href.startsWith("https:") ? "noreferrer" : undefined}
              className={`font-mono text-[11px] sm:text-xs tracking-wide transition-colors ${
                pathname.startsWith(href) ? "text-[#ef4444]" : "text-[#777777] hover:text-[#f5f5f0]"
              }`}
            >
              {label}
            </Link>
          ))}
        </div>
      </div>
    </nav>
  );
}
