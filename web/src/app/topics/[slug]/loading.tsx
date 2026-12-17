export default function TopicDetailLoading() {
  return (
    <div className="mx-auto max-w-7xl space-y-5">
      <div className="page-panel h-48 animate-pulse p-6" />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="page-panel h-96 animate-pulse p-6" />
        <div className="page-panel h-72 animate-pulse p-6" />
      </div>
    </div>
  );
}
