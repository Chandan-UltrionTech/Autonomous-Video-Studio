import React from "react";
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame} from "remotion";

function Orbit() {
  const f = useCurrentFrame();
  const angle = 2 * Math.PI * f / 24;
  return <AbsoluteFill style={{backgroundColor:"#091e2d"}}>
    <svg viewBox="0 0 320 180">
      <ellipse cx="160" cy="90" rx="116" ry="53" fill="none" stroke="#35647c" strokeWidth="2"/>
      <circle cx="160" cy="90" r="19" fill="#ffca67"/>
      <circle cx={160+116*Math.cos(angle)} cy={90+53*Math.sin(angle)} r="10" fill="#72e5d8"/>
    </svg>
  </AbsoluteFill>;
}
registerRoot(() => <Composition id="Orbit" component={Orbit} width={320} height={180} fps={12} durationInFrames={24}/>);
