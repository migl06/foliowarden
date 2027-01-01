import { ChevronDown } from 'lucide-react';
import { useNarrow } from './Fold';

/** A select whose chosen entry may be long. A closed select cuts it, so on the phone the words stand below the select, which cannot be seen, and wrap.
    text: the chosen entry as it is listed. */
export function WrapSelect({ text, className, children, ...rest }) {
  const narrow = useNarrow();
  if (!narrow) return <select className={className} {...rest}>{children}</select>;
  return (
    <span data-wrap-select className={`relative flex items-center gap-2 min-h-11 focus-within:border-sky-500 ${className}`}>
      <span aria-hidden="true" className="min-w-0 flex-1 text-base leading-snug break-words">{text}</span>
      <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-slate-400" />
      <select className="absolute inset-0 w-full h-full opacity-0" {...rest}>{children}</select>
    </span>
  );
}
