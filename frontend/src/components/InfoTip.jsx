import { useId } from 'react';

export function InfoTip({ children, text, title, align = 'left', icon = '?' }) {
  const id = useId();
  return (
    <span className={`tip-wrap ${align === 'right' ? 'right' : ''}`} tabIndex={0} aria-describedby={id}>
      {children || <span className="tip-icon" aria-hidden="true">{icon}</span>}
      <span className="tip-box" role="tooltip" id={id}>
        {title && <strong>{title}<br /></strong>}
        {text}
      </span>
    </span>
  );
}
