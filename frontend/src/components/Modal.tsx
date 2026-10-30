import { t } from "../locales/i18n";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
export function Modal({
  title,
  description,
  children,
  close,
  wide = false,
  dismissible = true,
}: {
  title: string;
  description: string;
  children: ReactNode;
  close: () => void;
  wide?: boolean;
  dismissible?: boolean;
}) {
  return (
    <Dialog.Root open onOpenChange={(open) => !open && dismissible && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className={"modal" + (wide ? " wide" : "")}
          onEscapeKeyDown={event => { if (!dismissible) event.preventDefault(); }}
          onPointerDownOutside={event => { if (!dismissible) event.preventDefault(); }}>
          <Dialog.Title title={title}>{title}</Dialog.Title>
          <Dialog.Description>{description}</Dialog.Description>
          {dismissible && <Dialog.Close className="icon close" aria-label={t("关闭")}>
            <X size={20} />
          </Dialog.Close>}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
