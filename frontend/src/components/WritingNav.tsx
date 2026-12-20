export function WritingNav({ active }: { active: "courses" | "studio" }) {
  return (
    <header className="writing-nav">
      <a className="writing-brand" href="#/" aria-label="Decalove home"><img className="writing-brand-mark" src="/favicon.png" alt="" width={33} height={33} /> Decalove</a>
      <nav aria-label="Main navigation">
        <a href="#/play">Play the story</a>
        <a href="#/courses" aria-current={active === "courses" ? "page" : undefined}>Writing courses</a>
        <a href="#/editor">Game editor</a>
        <a href="#/studio" aria-current={active === "studio" ? "page" : undefined}>Writing Studio <span aria-hidden="true">↗</span></a>
      </nav>
    </header>
  );
}
