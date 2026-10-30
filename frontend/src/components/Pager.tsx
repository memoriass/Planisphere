import { t, tf } from "../locales/i18n";
import { ChevronLeft, ChevronRight } from "lucide-react";
export function Pager({
  stack,
  next,
  label,
  change,
}: {
  stack: number[];
  next: number | null;
  label: string;
  change: (values: number[]) => void;
}) {
  return (
    <div className="pager">
      <span>
        {label}{t("· 第")}{stack.length}{t("页")}</span>
      <button
        aria-label={tf("{0}上一页", label)}
        disabled={stack.length < 2}
        onClick={() => change(stack.slice(0, -1))}
      >
        <ChevronLeft size={16} />{t("上一页")}</button>
      <button
        aria-label={tf("{0}下一页", label)}
        disabled={!next}
        onClick={() => next && change([...stack, next])}
      >{t("下一页")}<ChevronRight size={16} />
      </button>
    </div>
  );
}
