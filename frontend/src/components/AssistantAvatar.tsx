import React from 'react';

interface Props {
  size?: 'sm' | 'md' | 'lg';
}

const SIZE_CLS = {
  sm: 'h-7 w-7',
  md: 'h-10 w-10',
  lg: 'h-12 w-12',
};

export const AssistantAvatar: React.FC<Props> = ({ size = 'md' }) => (
  <div
    className={`${SIZE_CLS[size]} shrink-0 overflow-hidden rounded-full bg-gradient-to-br from-[#0f172a] via-[#064e3b] to-[#00a884] p-0.5 shadow-sm ring-1 ring-white/25 flex items-center justify-center`}
    aria-label="Alumnx AI Labs Assistant"
  >
    <svg viewBox="0 0 64 64" className="h-full w-full" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="32" cy="32" r="30" fill="#0B141A" />
      <path
        d="M32 12L49 48H41.5L32 27.5L22.5 48H15L32 12Z"
        fill="#FFFFFF"
      />
      <circle cx="32" cy="38" r="5.5" fill="#F97316" />
      <circle cx="32" cy="38" r="2.5" fill="#FEF08A" />
    </svg>
  </div>
);
