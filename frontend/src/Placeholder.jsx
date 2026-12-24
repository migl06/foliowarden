/** Holds the final place of content that is not there yet, or says in the same place that there is none. */
export function Placeholder({ h, pending = true, className = '', children }) {
  return (
    <div data-pending={pending || undefined} style={{ minHeight: h }} className={`flex items-center justify-center text-sm text-slate-500 text-center px-4 ${className}`}>
      {children}
    </div>
  );
}
