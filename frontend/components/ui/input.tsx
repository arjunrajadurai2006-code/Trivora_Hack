import * as React from 'react';

import { cn } from '@/lib/utils';

export interface InputProps
  extends React.InputHTMLAttributes<HTMLInputElement> {}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type, ...props }, ref) => {
    return (
      <input
        type={type}
        className={cn(
          'flex h-10 w-full rounded-lg border border-[rgba(201,200,221,0.18)] bg-[rgba(8,13,32,0.65)] px-3 py-2 text-sm text-[#F4F3FF] transition-colors file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-foreground placeholder:text-[#7885A8] hover:border-[rgba(140,55,182,0.45)] focus-visible:border-[#8C37B6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[rgba(140,55,182,0.32)] disabled:cursor-not-allowed disabled:bg-[var(--color-disabled-background)] disabled:text-[var(--color-disabled-text)]',
          className
        )}
        ref={ref}
        {...props}
      />
    );
  }
);
Input.displayName = 'Input';

export { Input };
