import * as D from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "./button";

export function Modal({ open, onOpenChange, title, description, children, footer, size = "md" }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: string; description?: ReactNode; children?: ReactNode; footer?: ReactNode; size?: "md" | "lg";
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-slate-950/40 backdrop-blur-[2px] fade-in" />
        <D.Content className={`fixed left-1/2 top-1/2 z-50 w-[calc(100vw-2rem)] ${size === "lg" ? "max-w-2xl" : "max-w-lg"} -translate-x-1/2 -translate-y-1/2 rounded-2xl bg-white shadow-[var(--shadow-pop)] fade-in max-h-[90vh] overflow-y-auto`}>
          <div className="flex items-start justify-between gap-4 px-6 pt-5">
            <div>
              <D.Title className="text-base font-semibold text-slate-900">{title}</D.Title>
              {description ? <D.Description className="mt-1 text-sm text-slate-500">{description}</D.Description> : <D.Description className="sr-only">{title}</D.Description>}
            </div>
            <D.Close className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600" aria-label="Close"><X className="size-4" /></D.Close>
          </div>
          <div className="px-6 py-4">{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t border-slate-100 px-6 py-4">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** Confirmation dialog for destructive or consequential actions. */
export function Confirm({ trigger, title, description, confirmLabel = "Confirm", danger, onConfirm }: {
  trigger: ReactNode; title: string; description: ReactNode; confirmLabel?: string; danger?: boolean; onConfirm: () => Promise<unknown> | void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <span onClick={() => setOpen(true)}>{trigger}</span>
      <Modal open={open} onOpenChange={setOpen} title={title} description={description}
        footer={<>
          <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant={danger ? "danger" : "primary"} loading={busy} onClick={async () => {
            setBusy(true);
            try { await onConfirm(); setOpen(false); } finally { setBusy(false); }
          }}>{confirmLabel}</Button>
        </>} />
    </>
  );
}
