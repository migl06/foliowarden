// The signs of the two things the KI does: round for a question, square for a change of the dashboard.
import { LayoutGrid } from 'lucide-react';

export const AskMark = ({ size = 18 }) => <span aria-hidden className="ki-ring" style={{ width: size, height: size }} />;

export const EditMark = ({ size = 18 }) => (
  <span aria-hidden className="ki-square" style={{ width: size, height: size }}><LayoutGrid size={Math.round(size * 0.6)} /></span>
);
