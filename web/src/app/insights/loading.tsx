export default function InsightsLoading() {
  return (
    <div className="space-y-4">
      <div className="page-panel space-y-3 p-6">
        <div className="h-7 w-48 rounded bg-subtle motion-safe:animate-pulse" />
        <div className="h-4 w-96 max-w-full rounded bg-subtle motion-safe:animate-pulse" />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {[1, 2, 3, 4].map((k) => (
          <div key={k} className="page-panel space-y-3 p-5">
            <div className="h-6 w-3/4 rounded bg-subtle motion-safe:animate-pulse" />
            <div className="h-14 w-full rounded bg-subtle motion-safe:animate-pulse" />
          </div>
        ))}
      </div>
    </div>
  );
}
