export default function ExpressLoading() {
  return (
    <div className="space-y-4">
      <div className="page-panel space-y-4 p-6">
        <div className="h-7 w-48 rounded bg-subtle motion-safe:animate-pulse" />
        <div className="h-10 w-full rounded-xl bg-subtle motion-safe:animate-pulse" />
        <div className="flex gap-2">
          {[80, 96, 88, 104, 92].map((w, i) => (
            <div key={i} className="h-8 rounded-lg bg-subtle motion-safe:animate-pulse" style={{ width: w }} />
          ))}
        </div>
      </div>
      {[1, 2, 3].map((k) => (
        <div key={k} className="page-panel space-y-3 p-5">
          <div className="h-5 w-56 rounded bg-subtle motion-safe:animate-pulse" />
          <div className="h-16 w-full rounded bg-subtle motion-safe:animate-pulse" />
        </div>
      ))}
    </div>
  );
}
