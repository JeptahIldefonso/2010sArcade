export type GameStatus = "playable" | "in_preservation";

export interface GameEntry {
  slug: string;
  title: string;
  status: GameStatus;
  statusLabel: "Playable now" | "In preservation";
  genres: readonly string[];
  tagline: string;
  description: string;
  runtime: string;
  backend: string;
  saveModes: string;
  statusDetail: string;
  cover: string;
  coverAlt: string;
}

export const GAME_CATALOG: readonly GameEntry[] = [
  {
    slug: "social_empires",
    title: "Social Empires",
    status: "playable",
    statusLabel: "Playable now",
    genres: ["Strategy", "Social", "Fantasy"],
    tagline: "Build a kingdom, raise an army, and rule a cartoon medieval world.",
    description:
      "A medieval fantasy strategy game from the Flash era. Grow your village, train troops, and raid rival kingdoms. It runs in the browser on WebAssembly Ruffle with a preserved JSON POST backend and optional Google cloud saves.",
    runtime: "WebAssembly Ruffle (self-hosted)",
    backend: "JSON POST game server",
    saveModes: "Google cloud saves + ephemeral Guest sessions",
    statusDetail: "Playable now through the same-origin game runtime.",
    cover: "/games/social_empires/cover.svg",
    coverAlt: "Original illustration of a sunny medieval village and castle on green hills.",
  },
  {
    slug: "social_wars",
    title: "Social Wars",
    status: "playable",
    statusLabel: "Playable now",
    genres: ["Strategy", "Sci-fi"],
    tagline: "Command a futuristic base and battle across a sci-fi frontier.",
    description:
      "A sci-fi strategy game from the Flash era. Build your base, train futuristic units, and run missions on WebAssembly Ruffle with a preserved JSON POST backend, optional Cloudflare R2 static assets, and Google cloud saves.",
    runtime: "WebAssembly Ruffle (self-hosted)",
    backend: "JSON POST game server",
    saveModes: "Google cloud saves + ephemeral Guest sessions",
    statusDetail:
      "Playable now through the same-origin game runtime. Note: upstream Ruffle #24594 sprite-SWF loading must be re-verified once the 470 MB asset bundle is uploaded to R2.",
    cover: "/games/social_wars/cover.svg",
    coverAlt: "Original illustration of a futuristic base and dropship on an alien coast.",
  },
  {
    slug: "empires_and_allies",
    title: "Empires & Allies",
    status: "playable",
    statusLabel: "Playable now",
    genres: ["Strategy", "Modern military"],
    tagline: "Command modern armies across land, sea, and air.",
    description:
      "A modern-military strategy game from the Flash era. Build your island base and command forces on WebAssembly Ruffle with a preserved PyAMF / AMF0-AMF3 backend, Ruffle AMF normalization shim, optional Cloudflare R2 assets, and Google cloud saves.",
    runtime: "WebAssembly Ruffle with AMF normalization shim",
    backend: "PyAMF / AMF3 game server",
    saveModes: "Google cloud saves + ephemeral Guest sessions",
    statusDetail:
      "Playable now through the same-origin game runtime. Note: R2 static assets (SWF/XML/sprites) and the upstream 9-slice Ruffle build (ruffle-rs/ruffle#23681) must be uploaded before live browser playback.",
    cover: "/games/empires_and_allies/cover.svg",
    coverAlt: "Original illustration of a coastal military scene with a destroyer and jets at dawn.",
  },
  {
    slug: "farmville_1",
    title: "FarmVille 1",
    status: "playable",
    statusLabel: "Playable now",
    genres: ["Farming", "Social"],
    tagline: "Plant, harvest, and grow a farm alongside your neighbors.",
    description:
      "A social farming classic running in the browser on WebAssembly Ruffle with a preserved PyAMF backend, in-memory XML/AMF config loading, optional Cloudflare R2 / read-only volume assets, and Google cloud saves.",
    runtime: "WebAssembly Ruffle (self-hosted)",
    backend: "PyAMF / AMF0-AMF3 game server",
    saveModes: "Google cloud saves + ephemeral Guest sessions",
    statusDetail:
      "Playable now through the same-origin game runtime. Note: the 17.81 GiB archive.org WARC bundle exceeds R2's 10 GB free tier and must be pruned or mounted read-only before live asset playback.",
    cover: "/games/farmville_1/cover.svg",
    coverAlt: "Original illustration of a red barn, wheat fields, and tractor under a blue summer sky.",
  },
  {
    slug: "cityville",
    title: "CityVille",
    status: "playable",
    statusLabel: "Playable now",
    genres: ["City builder", "Social"],
    tagline: "Grow a quiet town into a busy, bustling city.",
    description:
      "A city-building classic backed by a heterogeneous C# / .NET 10 integration host (aligned with besuper/CityVilleDotnet), isolated cityville PostgreSQL EF Core schema, asymmetric JWKS + arcade_session cookie auth, Guest in-memory isolation, and Ruffle AMF #22965 normalization.",
    runtime: "WebAssembly Ruffle with .NET 10 AMF shim",
    backend: "C# / .NET 10 + Npgsql EF Core (cityville schema)",
    saveModes: "Google cloud saves + ephemeral Guest sessions",
    statusDetail:
      "Playable now through the same-origin .NET 10 runtime. Note: copyrighted Zynga assets (Game_rev2013.swf, XMLs, assets/) must be uploaded to R2, and upstream Ruffle #22848 UI offsets remain open.",
    cover: "/games/cityville/cover.svg",
    coverAlt: "Original illustration of a cheerful downtown skyline at dusk with a water tower and ferris wheel.",
  },
] as const;

export const PLAYABLE_SLUGS: readonly string[] = GAME_CATALOG.filter(
  (game) => game.status === "playable",
).map((game) => game.slug);

export function getGameBySlug(slug: string): GameEntry | undefined {
  return GAME_CATALOG.find((game) => game.slug === slug);
}

export function isPlayableGame(game: GameEntry): boolean {
  return game.status === "playable";
}
