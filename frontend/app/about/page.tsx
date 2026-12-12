const socials = [
  { label: "github", href: "https://github.com/adityataps" },
  { label: "linkedin", href: "https://linkedin.com/in/adityatapshalkar" },
  { label: "email", href: "mailto:aditya@tapshalkar.com" },
  { label: "resume", href: "https://adityataps.github.io/resume/Resume_Aditya_Tapshalkar.pdf" },
];

export default function About() {
  return (
    <div className="mx-auto max-w-2xl px-6 py-16">
      <p className="font-mono text-[#ef4444] text-xs tracking-widest uppercase mb-8">~/about</p>

      <div className="space-y-4 text-[#777777] text-sm leading-relaxed mb-12">
        <p>
          I&apos;m Aditya — an ML/AI engineer working at the intersection of language models,
          knowledge systems, and real-world product.
        </p>
        <p>
          Currently building tapshalkar.com. Explore my timeline for education,
          experience, and projects, or ask my AI representative on the homepage.
        </p>
        <ul className="space-y-1 pt-2">
          {[
            "coffee addict",
            "swimmer",
            "homelab hobbyist",
            "dad of two cats",
          ].map((item) => (
            <li key={item} className="font-mono text-xs text-[#555555] before:content-['>_$_'] before:text-[#ef4444]">
              {item}
            </li>
          ))}
        </ul>
      </div>

      <h2 className="font-serif text-xl font-bold text-[#f5f5f0] mb-4">Links</h2>
      <div className="flex gap-3">
        {socials.map(({ label, href }) => (
          <a
            key={label}
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="font-mono text-xs border border-[#1e1e1e] text-[#777777] hover:text-[#ef4444] hover:border-[#ef4444] transition-colors px-3 py-1.5"
          >
            {label}
          </a>
        ))}
      </div>
    </div>
  );
}
