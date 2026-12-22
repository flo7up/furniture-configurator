import { useEffect, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { clone } from "three/examples/jsm/utils/SkeletonUtils.js";
import child10 from "./child-10.glb?url";
import child3 from "./child-3.glb?url";
import child6 from "./child-6.glb?url";
import man from "./man.glb?url";
import shoesAdult from "./shoes-adult.glb?url";
import shoesChild from "./shoes-child.glb?url";
import woman from "./woman.glb?url";

/** The loaded models (scripts/build_people.py), fetched only when someone asks to see them. */
const URLS = {
  woman, man, "child-3": child3, "child-6": child6, "child-10": child10, "shoes-adult": shoesAdult, "shoes-child": shoesChild,
};
export type ModelFile = keyof typeof URLS;

const loader = new GLTFLoader();
const cache = new Map<ModelFile, Promise<THREE.Group>>();

function load(file: ModelFile): Promise<THREE.Group> {
  let p = cache.get(file);
  if (!p) {
    p = loader.loadAsync(URLS[file]).then((g) => {
      g.scene.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        o.castShadow = o.receiveShadow = true;
        o.frustumCulled = false; // a posed figure leaves its resting box
      });
      return g.scene;
    });
    p.catch(() => cache.delete(file)); // a dropped connection: try again next time
    cache.set(file, p);
  }
  return p;
}

/** A copy of a model of its own (its bones can be posed), or null while it loads or when it could not be. */
export function useModel(file: ModelFile): THREE.Group | null {
  const [got, setGot] = useState<{ file: ModelFile; scene: THREE.Group } | null>(null);
  useEffect(() => {
    let on = true;
    load(file).then(
      (s) => on && setGot({ file, scene: clone(s) as THREE.Group }),
      (e) => console.warn("Figure not loaded:", e),
    );
    return () => void (on = false);
  }, [file]);
  return got?.file === file ? got.scene : null;
}
