import { Fragment } from "react";
import { ArrowUpRight, Globe, Sparkles, Upload } from "lucide-react";
import type { HomepageSettings } from "../../services/api";
import { LandingPhotoFlow } from "./LandingPhotoFlow";

export function LandingHero({ settings, onAction, onOpenAlbum, active }: {
  settings: HomepageSettings; onAction: (action: HomepageSettings["primaryAction"]) => void;
  onOpenAlbum: (id: number) => void; active: boolean;
}) {
  const lines = settings.headline.split("\n");
  const PrimaryIcon = settings.primaryAction === "upload" ? Upload : settings.primaryAction === "public" ? Globe : Sparkles;
  return <div className="explore-container landing-container">
    <section className="landing-hero" aria-labelledby="landing-title">
      <div className="landing-copy">
        <h1 id="landing-title">{lines.map((line, index) => <Fragment key={index}>{index > 0 && <br />}
          {index === lines.length - 1 && index > 0 ? <span>{line}</span> : line}</Fragment>)}</h1>
        <div className="landing-actions">
          <button className="landing-enter" onClick={() => onAction(settings.primaryAction)}><PrimaryIcon size={18} />{settings.primaryLabel}</button>
          <button className="landing-explore" onClick={() => onAction(settings.secondaryAction)}>{settings.secondaryLabel} <ArrowUpRight size={17} /></button>
        </div>
      </div>
      <LandingPhotoFlow settings={settings} onOpenAlbum={onOpenAlbum} active={active} />
    </section>
  </div>;
}
