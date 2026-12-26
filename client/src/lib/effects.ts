/** iMessage bubble and screen effects. `name` is what the hub accepts; `id` is
 *  Apple's identifier, which received messages carry. */
export interface Effect { name: string; label: string; emoji: string; kind: "bubble" | "screen"; id: string }

export const EFFECTS: Effect[] = [
  { name: "slam", label: "Slam", emoji: "💥", kind: "bubble", id: "com.apple.MobileSMS.expressivesend.impact" },
  { name: "loud", label: "Loud", emoji: "📢", kind: "bubble", id: "com.apple.MobileSMS.expressivesend.loud" },
  { name: "gentle", label: "Gentle", emoji: "🪶", kind: "bubble", id: "com.apple.MobileSMS.expressivesend.gentle" },
  { name: "invisible-ink", label: "Invisible ink", emoji: "🫥", kind: "bubble", id: "com.apple.MobileSMS.expressivesend.invisibleink" },
  { name: "balloons", label: "Balloons", emoji: "🎈", kind: "screen", id: "com.apple.messages.effect.CKHappyBirthdayEffect" },
  { name: "confetti", label: "Confetti", emoji: "🎉", kind: "screen", id: "com.apple.messages.effect.CKConfettiEffect" },
  { name: "love", label: "Love", emoji: "💗", kind: "screen", id: "com.apple.messages.effect.CKHeartEffect" },
  { name: "lasers", label: "Lasers", emoji: "🔆", kind: "screen", id: "com.apple.messages.effect.CKLasersEffect" },
  { name: "fireworks", label: "Fireworks", emoji: "🎆", kind: "screen", id: "com.apple.messages.effect.CKFireworksEffect" },
  { name: "celebration", label: "Celebration", emoji: "✨", kind: "screen", id: "com.apple.messages.effect.CKSparklesEffect" },
  { name: "echo", label: "Echo", emoji: "🔁", kind: "screen", id: "com.apple.messages.effect.CKEchoEffect" },
  { name: "spotlight", label: "Spotlight", emoji: "🔦", kind: "screen", id: "com.apple.messages.effect.CKSpotlightEffect" },
];

/** The effect for a received message's identifier or a name, if known. */
export function effectFor(idOrName: string | null | undefined): Effect | undefined {
  if (!idOrName) return undefined;
  return EFFECTS.find((e) => e.id === idOrName || e.name === idOrName);
}
