// Hiyori's Live2D model: how she is framed and which of her own motions she uses.
// Vertical landmarks are fractions of the model canvas height, horizontal ones fractions of its width,
// calibrated against her rendered silhouette.
export const HIYORI = {
  file: 'Hiyori/Hiyori.model3.json',
  headTop: 0.073, eyes: 0.177, chin: 0.245, chest: 0.35, hips: 0.52, feet: 0.977,
  headX: 0.5, headR: 0.1,
  tapMotion: ['TapBody', 0],
  // body language from her own motion library (Idle group indices)
  emotionMotions: { excited: ['Idle', 6], love: ['Idle', 4], shy: ['Idle', 5] },
  motionHeadWeight: 0.45,
};
