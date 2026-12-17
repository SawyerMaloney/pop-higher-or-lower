import "./Landing.css";

export default function Landing() {
  return (
    <div className="app">
      <header className="hud">
        <div className="wordmark">
          <span className="wm-eyebrow">A population game</span>
          <span className="wm-title">deignan.dev</span>
        </div>
      </header>

      <main className="landing-main">
        <p className="landing-intro">Two small geography games.</p>

        <a className="landing-card" href="https://population.deignan.dev">
          <span className="landing-card-title">Higher or Lower</span>
          <span className="landing-card-sub">
            Tap the country with the higher population. Keep going until
            you miss one.
          </span>
          <span className="landing-card-cta">Play →</span>
        </a>

        <a className="landing-card" href="https://africa.deignan.dev">
          <span className="landing-card-title">The Africa Game</span>
          <span className="landing-card-sub">
            Name all 54 African countries by land area, largest to
            smallest — hints get bigger when you get stuck.
          </span>
          <span className="landing-card-cta">Play →</span>
        </a>
      </main>
    </div>
  );
}
