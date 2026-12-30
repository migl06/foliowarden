// Keeps a part that fails while drawing from taking the rest of the app with it. Nothing is sent anywhere.
import { Component, useRef, useState } from 'react';
import { TriangleAlert } from 'lucide-react';
import { crashText } from './crashText.js';
import { t } from './i18n';

const button = 'px-3 py-1.5 rounded-lg text-sm border border-slate-700 text-slate-200 hover:bg-slate-800';

function Crashed({ error, stack, outer, onRetry }) {
  const text = crashText(error, stack);
  const shown = useRef(null);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch { // no clipboard at this address: marked, to be copied by hand
      window.getSelection().selectAllChildren(shown.current);
    }
  };
  return (
    <div role="alert" data-crash className={`rounded-xl border border-rose-500/30 bg-rose-500/[0.06] p-4 space-y-3 text-center ${outer ? 'max-w-lg mx-auto mt-16' : ''}`}>
      <p className="flex items-center justify-center gap-2 text-sm text-slate-200"><TriangleAlert size={16} className="shrink-0 text-rose-300" />{t(outer ? 'crash.app' : 'crash.part')}</p>
      <div className="flex flex-wrap justify-center gap-2">
        <button type="button" onClick={onRetry} className={button}>{t('crash.retry')}</button>
        {outer && <button type="button" onClick={() => location.reload()} className={button}>{t('crash.reload')}</button>}
      </div>
      <details className="text-left text-xs text-slate-400">
        <summary className="cursor-pointer text-center min-h-6">{t('crash.details')}</summary>
        <pre ref={shown} className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words select-text rounded-lg bg-slate-950 p-2">{text}</pre>
        <button type="button" onClick={copy} className={`mt-2 ${button}`}>{t(copied ? 'crash.copied' : 'crash.copy')}</button>
      </details>
    </div>
  );
}

/** A change of `resetKey` (another tab, another depot) tries again by itself. */
export class ErrorBoundary extends Component {
  state = { failed: null };

  static getDerivedStateFromError(error) { return { failed: { error, stack: '' } }; }

  componentDidCatch(error, info) { this.setState({ failed: { error, stack: info.componentStack } }); }

  componentDidUpdate(before, was) {
    if (was.failed && this.state.failed && before.resetKey !== this.props.resetKey) this.setState({ failed: null });
  }

  render() {
    const { failed } = this.state;
    return failed ? <Crashed {...failed} outer={this.props.outer} onRetry={() => this.setState({ failed: null })} /> : this.props.children;
  }
}
