import React from "react";
import { Logo } from "./Logo";

export const PlanetOrb: React.FC = () => {
  return (
    <div className="adx-planet-wrap" aria-hidden="true">
      <span className="adx-planet-halo" />
      <div className="adx-planet-sphere">
        <Logo size={54} showWordmark={false} monochrome />
      </div>
      <span className="adx-planet-ring" />
      <span className="adx-planet-spark" />
    </div>
  );
};
