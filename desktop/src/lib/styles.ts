export const btnBase =
  'inline-flex select-none items-center justify-center gap-1.5 whitespace-nowrap rounded-lg text-[12.5px] font-medium transition-all duration-150 disabled:pointer-events-none disabled:opacity-40';

export const btnPrimary =
  'bg-accent text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.18),0_8px_20px_-10px_rgba(99,102,241,0.85)] hover:bg-accent-soft active:brightness-95';

export const btnSecondary =
  'border border-hairline bg-card text-ink hover:border-hairline-strong hover:bg-card-2';

export const btnGhost = 'text-ink-2 hover:bg-hover hover:text-ink';

export const btnDanger =
  'border border-danger/25 bg-danger/10 text-danger hover:border-danger/40 hover:bg-danger/15';

export const btnSize = {
  xs: 'h-7 px-2.5 text-[11.5px]',
  sm: 'h-8 px-3',
  md: 'h-9 px-4 text-[13px]',
} as const;

export const inputBase =
  'h-9 w-full rounded-lg border border-hairline bg-canvas/60 px-3 text-[13px] text-ink placeholder:text-ink-3 transition-colors focus:border-accent/60 focus:ring-2 focus:ring-accent/15';

export const menuContent =
  'z-[85] min-w-[190px] rounded-xl border border-hairline bg-card p-1 shadow-[0_18px_50px_-14px_rgba(0,0,0,0.7),0_0_0_1px_rgba(255,255,255,0.03)] studio-menu';

export const menuItem =
  'flex cursor-pointer select-none items-center gap-2 rounded-lg px-2.5 py-1.5 text-[12.5px] text-ink-2 outline-none transition-colors data-[highlighted]:bg-hover data-[highlighted]:text-ink data-[disabled]:pointer-events-none data-[disabled]:opacity-40';
