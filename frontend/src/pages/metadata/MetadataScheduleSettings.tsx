import { t, tf } from "../../locales/i18n";
import type { MetadataSchedule } from "../../services/metadata-api";

const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

export function MetadataScheduleSettings({ schedule, readyDelaySeconds, readyJitterSeconds, changeSchedule, changeDelay }: {
  schedule: MetadataSchedule;
  readyDelaySeconds: number;
  readyJitterSeconds: number;
  changeSchedule: (schedule: MetadataSchedule) => void;
  changeDelay: (readyDelaySeconds: number, readyJitterSeconds: number) => void;
}) {
  const timed = schedule.mode !== "anytime";
  return <section className="metadata-section" aria-labelledby="metadata-policy-schedule">
    <h3 id="metadata-policy-schedule">{t("何时处理")}</h3>
    <label>{t("运行时间")}<select value={schedule.mode} onChange={event => changeSchedule({
      ...schedule, mode: event.target.value as MetadataSchedule["mode"],
      start: event.target.value === "anytime" ? null : schedule.start || "09:00",
      end: event.target.value === "anytime" ? null : schedule.end || "18:00",
      weekdays: event.target.value === "weekly" ? schedule.weekdays.length ? schedule.weekdays : [1] : [],
    })}>
      <option value="anytime">{t("随时运行")}</option>
      <option value="daily">{t("每天指定时段")}</option>
      <option value="weekly">{t("每周指定日期和时段")}</option>
    </select></label>
    {timed && <>
      <label>{t("时区")}<input value={schedule.timezone} maxLength={80} list="metadata-timezones"
        onChange={event => changeSchedule({...schedule, timezone: event.target.value})} /></label>
      <datalist id="metadata-timezones"><option value="Asia/Taipei" /><option value="UTC" />
        <option value="Asia/Tokyo" /><option value="Europe/London" /><option value="America/Los_Angeles" /></datalist>
      <div className="metadata-time-range"><label>{t("开始时间")}<input type="time" value={schedule.start || ""}
        onChange={event => changeSchedule({...schedule, start: event.target.value})} /></label>
        <label>{t("结束时间")}<input type="time" value={schedule.end || ""}
          onChange={event => changeSchedule({...schedule, end: event.target.value})} /></label></div>
      {schedule.mode === "weekly" && <fieldset className="metadata-weekdays"><legend>{t("运行日期")}</legend>
        {weekdays.map((day, index) => <label key={day}><input type="checkbox" checked={schedule.weekdays.includes(index + 1)}
          onChange={event => changeSchedule({...schedule, weekdays: event.target.checked
            ? [...schedule.weekdays, index + 1].sort() : schedule.weekdays.filter(value => value !== index + 1)})} />{t(day)}</label>)}
      </fieldset>}
      <p className="hint">{t("跨午夜时段归开始日，例如周一 23:00 至周二 02:00 属周一。")}</p>
    </>}
    {!timed && <p className="hint">{tf("使用时区：{0}。", schedule.timezone)}</p>}
    <div className="metadata-time-range"><label>{t("新图就绪后延迟（秒）")}<input type="number" min={0} max={86400}
      value={readyDelaySeconds} onChange={event => changeDelay(Number(event.target.value), readyJitterSeconds)} /></label>
      <label>{t("附加随机延迟上限（秒）")}<input type="number" min={0} max={3600}
        value={readyJitterSeconds} onChange={event => changeDelay(readyDelaySeconds, Number(event.target.value))} /></label></div>
    <p className="hint">{t("新图会在基础延迟后再等待 0 至附加延迟上限；历史补齐和重试也遵守运行时段。")}</p>
  </section>;
}
