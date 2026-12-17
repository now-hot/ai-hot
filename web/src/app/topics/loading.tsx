export default function TopicsLoading() {
  return (
    <div className="space-y-6">
      <div className="page-panel p-6">
        <div className="h-6 w-48 animate-pulse rounded bg-subtle" />
        <div className="mt-3 h-4 w-80 animate-pulse rounded bg-subtle" />
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {[1, 2, 3, 4, 5, 6].map((i) => (
          <div key={i} className="page-panel h-56 animate-pulse p-4" />
        ))}
      </div>
    </div>
  );
}
