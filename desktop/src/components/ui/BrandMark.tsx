interface BrandMarkProps {
  size?: number;
  className?: string;
}

export function BrandMark({ size = 22, className }: BrandMarkProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="studio-brand-gradient" x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
          <stop stopColor="#7378f7" />
          <stop offset="0.55" stopColor="#5b5ff0" />
          <stop offset="1" stopColor="#3f3bd0" />
        </linearGradient>
      </defs>
      <rect x="1.25" y="1.25" width="21.5" height="21.5" rx="6.2" fill="url(#studio-brand-gradient)" />
      <rect
        x="1.25"
        y="1.25"
        width="21.5"
        height="21.5"
        rx="6.2"
        stroke="rgba(255,255,255,0.26)"
        strokeWidth="0.7"
      />
      <path
        d="M12 5.1 18.2 8.65v7.1L12 19.3 5.8 15.75v-7.1L12 5.1Z"
        stroke="white"
        strokeOpacity="0.94"
        strokeWidth="1.25"
        strokeLinejoin="round"
      />
      <path
        d="M6 8.85 12 12.3l6-3.45M12 12.3v6.75"
        stroke="white"
        strokeOpacity="0.62"
        strokeWidth="1.15"
        strokeLinejoin="round"
      />
      <circle cx="12" cy="12.25" r="1.15" fill="white" />
    </svg>
  );
}
