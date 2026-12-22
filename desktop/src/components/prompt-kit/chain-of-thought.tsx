/**
 * Prompt Kit — ChainOfThought
 * Adapted from prompt-kit (https://github.com/ibelick/prompt-kit) under the MIT License.
 * Local changes: Studio obsidian tokens, Radix Collapsible motion from index.css,
 * named groups so nested primitives (e.g. Tool) can live inside steps, and no Next.js directives.
 */
import * as CollapsiblePrimitive from '@radix-ui/react-collapsible';
import { ChevronDown, Circle } from 'lucide-react';
import React from 'react';
import { cn } from '../../lib/utils';

const Collapsible = CollapsiblePrimitive.Root;
const CollapsibleTrigger = CollapsiblePrimitive.Trigger;
const CollapsibleContent = CollapsiblePrimitive.Content;

export type ChainOfThoughtItemProps = React.ComponentProps<'div'>;

export const ChainOfThoughtItem = ({ children, className, ...props }: ChainOfThoughtItemProps) => (
  <div className={cn('text-[12px] leading-relaxed text-ink-2', className)} {...props}>
    {children}
  </div>
);

export type ChainOfThoughtTriggerProps = React.ComponentProps<typeof CollapsibleTrigger> & {
  leftIcon?: React.ReactNode;
  swapIconOnHover?: boolean;
  /** Hide the trailing chevron (e.g. when the row is not expandable). */
  hideChevron?: boolean;
};

export const ChainOfThoughtTrigger = ({
  children,
  className,
  leftIcon,
  swapIconOnHover = true,
  hideChevron = false,
  ...props
}: ChainOfThoughtTriggerProps) => (
  <CollapsibleTrigger
    className={cn(
      'group/trigger flex w-full cursor-pointer items-center gap-2 rounded-lg px-1 py-1 text-left text-[12.5px] text-ink-2 outline-none transition-colors',
      'hover:bg-hover hover:text-ink disabled:cursor-default disabled:hover:bg-transparent',
      className,
    )}
    {...props}
  >
    {leftIcon ? (
      <span className="relative inline-flex h-5 w-5 shrink-0 items-center justify-center">
        <span
          className={cn(
            'inline-flex h-full w-full items-center justify-center transition-opacity duration-150',
            swapIconOnHover &&
              !hideChevron &&
              'group-hover/trigger:opacity-0 group-data-[state=open]/trigger:opacity-0',
          )}
        >
          {leftIcon}
        </span>
        {swapIconOnHover && !hideChevron ? (
          <ChevronDown className="absolute h-3.5 w-3.5 text-ink-3 opacity-0 transition-all duration-150 group-hover/trigger:opacity-100 group-data-[state=open]/trigger:rotate-180 group-data-[state=open]/trigger:opacity-100" />
        ) : null}
      </span>
    ) : (
      <span className="relative inline-flex h-5 w-5 shrink-0 items-center justify-center">
        <Circle className="h-1.5 w-1.5 fill-current text-ink-3" />
      </span>
    )}
    <span className="min-w-0 flex-1">{children}</span>
    {!leftIcon && !hideChevron ? (
      <ChevronDown className="h-3.5 w-3.5 shrink-0 text-ink-3 transition-transform duration-150 group-data-[state=open]/trigger:rotate-180" />
    ) : null}
  </CollapsibleTrigger>
);

export type ChainOfThoughtContentProps = React.ComponentProps<typeof CollapsibleContent>;

export const ChainOfThoughtContent = ({ children, className, ...props }: ChainOfThoughtContentProps) => {
  return (
    <CollapsibleContent
      className={cn(
        'overflow-hidden text-ink-2',
        'data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down',
        className,
      )}
      {...props}
    >
      <div className="relative ml-[13.5px] border-l border-hairline pb-1 pl-[17.5px] pt-1.5 group-data-[last=true]/step:border-transparent">
        <div className="min-w-0 space-y-2">{children}</div>
      </div>
    </CollapsibleContent>
  );
};

export type ChainOfThoughtProps = {
  children: React.ReactNode;
  className?: string;
};

export function ChainOfThought({ children, className }: ChainOfThoughtProps) {
  const childrenArray = React.Children.toArray(children);

  return (
    <div className={cn('space-y-0', className)}>
      {childrenArray.map((child, index) => (
        <React.Fragment key={index}>
          {React.isValidElement(child)
            ? React.cloneElement(child as React.ReactElement<ChainOfThoughtStepProps>, {
                isLast: index === childrenArray.length - 1,
              })
            : child}
        </React.Fragment>
      ))}
    </div>
  );
}

export type ChainOfThoughtStepProps = {
  children: React.ReactNode;
  className?: string;
  isLast?: boolean;
} & React.ComponentProps<typeof Collapsible>;

export const ChainOfThoughtStep = ({
  children,
  className,
  isLast = false,
  ...props
}: ChainOfThoughtStepProps) => {
  return (
    <Collapsible className={cn('group/step', className)} data-last={isLast} {...props}>
      {children}
      <div className="flex justify-start group-data-[last=true]/step:hidden" aria-hidden>
        <div className="ml-[13.5px] h-3 w-px bg-hairline" />
      </div>
    </Collapsible>
  );
};
