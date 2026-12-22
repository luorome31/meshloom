import { useEffect, useState } from 'react';
import { Box } from 'lucide-react';
import { cn } from '../../lib/utils';

interface AssetThumbProps {
  src?: string;
  alt?: string;
  className?: string;
  iconSize?: number;
}

export function AssetThumb({ src, alt, className, iconSize = 16 }: AssetThumbProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!src || failed) {
    return (
      <div className={cn('flex items-center justify-center bg-card-2 text-ink-3', className)}>
        <Box size={iconSize} strokeWidth={1.5} />
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt ?? ''}
      loading="lazy"
      draggable={false}
      onError={() => setFailed(true)}
      className={cn('object-cover', className)}
    />
  );
}
