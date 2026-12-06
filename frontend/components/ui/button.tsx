import * as React from 'react';
import { Slot } from '@radix-ui/react-slot';
import { cva, type VariantProps } from 'class-variance-authority';

import { cn } from '@/lib/utils';

const buttonVariants = cva(
  'inline-flex items-center justify-center whitespace-nowrap rounded-lg text-sm font-medium ring-offset-background transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus-ring)] focus-visible:ring-offset-1 disabled:pointer-events-none disabled:bg-[var(--color-disabled-background)] disabled:text-[var(--color-disabled-text)] disabled:opacity-75',
  {
    variants: {
      variant: {
        default:
          'bg-[linear-gradient(135deg,#8C37B6_0%,#623BBE_100%)] text-[#F4F3FF] shadow-[0_6px_20px_rgba(98,59,190,0.30),inset_0_1px_0_rgba(255,255,255,0.16)] hover:brightness-110 hover:shadow-[0_8px_24px_rgba(140,55,182,0.42)] active:brightness-95',
        destructive:
          'bg-destructive text-destructive-foreground hover:bg-destructive/90',
        outline:
          'border border-[rgba(201,200,221,0.18)] bg-[rgba(25,30,65,0.45)] text-foreground hover:border-[rgba(140,55,182,0.55)] hover:bg-[rgba(35,35,75,0.58)]',
        secondary:
          'border border-[rgba(201,200,221,0.16)] bg-[rgba(35,35,75,0.45)] text-foreground hover:border-[rgba(140,55,182,0.5)] hover:bg-[rgba(49,44,96,0.56)]',
        ghost: 'text-foreground hover:bg-[rgba(35,35,75,0.45)] hover:text-foreground',
        link: 'text-[#23D9F5] underline-offset-4 hover:text-[#78E8F5] hover:underline',
      },
      size: {
        default: 'h-10 px-4 py-2',
        sm: 'h-9 rounded-md px-3',
        lg: 'h-11 rounded-md px-8',
        icon: 'h-10 w-10',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : 'button';
    return (
      <Comp
        className={cn(buttonVariants({ variant, size, className }))}
        ref={ref}
        {...props}
      />
    );
  }
);
Button.displayName = 'Button';

export { Button, buttonVariants };
