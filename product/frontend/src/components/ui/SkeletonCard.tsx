import React from "react";

const SkeletonCard: React.FC = () => (
  <div className="rounded-2xl overflow-hidden ring-1 ring-white/[0.06] bg-ink-800">
    <div className="h-52 skeleton" />
    <div className="p-3.5 space-y-2.5">
      <div className="h-3.5 w-4/5 rounded skeleton" />
      <div className="h-3 w-2/5 rounded skeleton" />
      <div className="flex gap-1.5 pt-1">
        <div className="h-4 w-12 rounded-full skeleton" />
        <div className="h-4 w-10 rounded-full skeleton" />
      </div>
    </div>
  </div>
);

export default SkeletonCard;
