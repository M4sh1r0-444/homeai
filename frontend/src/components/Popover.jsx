import { useEffect, useRef, useState } from 'react';

export function Popover({ trigger, align = 'right', className = '', children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  const wrap = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (event) => {
      if (wrap.current && !wrap.current.contains(event.target)) setOpen(false);
    };
    const onKey = (event) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div className={`pop-wrap ${className}`} ref={wrap}>
      {typeof trigger === 'function' ? trigger({ open, toggle: () => setOpen((v) => !v), close: () => setOpen(false) }) : (
        <button type="button" className="btn-text muted" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {trigger}
        </button>
      )}
      {open && (
        <div className={`pop-menu open ${align === 'left' ? 'left' : ''}`}>
          {typeof children === 'function' ? children({ close: () => setOpen(false) }) : children}
        </div>
      )}
    </div>
  );
}
