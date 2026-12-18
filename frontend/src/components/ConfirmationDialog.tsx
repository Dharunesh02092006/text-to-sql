import { AlertTriangle, X } from "lucide-react";

interface ConfirmationDialogProps {
  open: boolean;
  action: string;
  target: string;
  onConfirm: () => void;
  onCancel: () => void;
  busy?: boolean;
}

export function ConfirmationDialog({
  open,
  action,
  target,
  onConfirm,
  onCancel,
  busy = false,
}: ConfirmationDialogProps) {
  if (!open) return null;
  const isUpdate = action === "update_record";
  const actionLabel = isUpdate ? "apply the requested update to" : "permanently delete";

  return (
    <div className="confirmation-overlay">
      <button
        type="button"
        className="confirmation-backdrop"
        aria-label="Cancel confirmation"
        onClick={onCancel}
        disabled={busy}
      />
      <section
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirmation-title"
        aria-describedby="confirmation-description"
        className="confirmation-panel"
      >
        <button
          type="button"
          className="icon-button absolute right-4 top-4"
          onClick={onCancel}
          disabled={busy}
          aria-label="Close confirmation"
        >
          <X size={17} />
        </button>
        <div className="flex items-start gap-4">
          <div className="confirmation-icon">
            <AlertTriangle size={19} />
          </div>
          <div className="min-w-0 flex-1 pr-5">
            <h2 id="confirmation-title" className="text-base font-semibold text-slate-100">
              {isUpdate ? "Confirm database update" : "Confirm destructive action"}
            </h2>
            <p id="confirmation-description" className="mt-2 text-sm leading-6 text-slate-400">
              You are about to {actionLabel}{" "}
              <span className="font-semibold text-rose-200">{target}</span>.
              {isUpdate ? " This may change multiple records." : " This cannot be undone."}
            </p>
            <p className="mt-3 text-xs leading-5 text-slate-500">
              {isUpdate
                ? "Confirm only if the requested change and target table are correct."
                : "Only confirm if this is the database you intended to remove."}
            </p>
          </div>
        </div>
        <div className="mt-7 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="dialog-button dialog-button-secondary"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="dialog-button dialog-button-danger"
          >
            {busy ? "Working…" : isUpdate ? "Confirm update" : "Confirm deletion"}
          </button>
        </div>
      </section>
    </div>
  );
}
