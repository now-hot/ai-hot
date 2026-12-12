export default function Loading() {
  return (
    <div className="space-y-4 py-8">
      <div className="h-8 w-64 animate-pulse rounded-lg bg-subtle" />
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {[1, 2, 3, 4].map((n) => (
          <div key={n} className="h-24 animate-pulse rounded-xl border border-line bg-surface" />
        ))}
      </div>
      <div className="h-72 animate-pulse rounded-xl border border-line bg-surface" />
    </div>
  );
}
