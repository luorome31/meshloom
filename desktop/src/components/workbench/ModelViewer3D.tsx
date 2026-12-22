import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { Loader2, RotateCcw, TriangleAlert } from 'lucide-react';
import { cn } from '../../lib/utils';

export interface ModelInfo {
  dimensions: { x: number; y: number; z: number };
  animations: string[];
}

interface ModelViewer3DProps {
  url: string;
  source?: string;
  activeAnimation?: string | null;
  autoRotate?: boolean;
  className?: string;
  onLoaded?: (info: ModelInfo) => void;
}

function disposeObject(root: THREE.Object3D): void {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.geometry) mesh.geometry.dispose();
    const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
    for (const material of materials) {
      for (const value of Object.values(material)) {
        if (value && typeof value === 'object' && (value as { isTexture?: boolean }).isTexture) {
          (value as THREE.Texture).dispose();
        }
      }
      material.dispose();
    }
  });
}

export function ModelViewer3D({
  url,
  source,
  activeAnimation = null,
  autoRotate = true,
  className,
  onLoaded,
}: ModelViewer3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [retryKey, setRetryKey] = useState(0);

  const onLoadedRef = useRef(onLoaded);
  onLoadedRef.current = onLoaded;
  const activeAnimationRef = useRef<string | null>(activeAnimation);
  const autoRotateRef = useRef(autoRotate);
  const controlsRef = useRef<OrbitControls | null>(null);
  const applyAnimationRef = useRef<(name?: string | null) => void>(() => undefined);
  const resetViewRef = useRef<() => void>(() => undefined);

  useEffect(() => {
    autoRotateRef.current = autoRotate;
    if (controlsRef.current) controlsRef.current.autoRotate = autoRotate;
  }, [autoRotate]);

  useEffect(() => {
    activeAnimationRef.current = activeAnimation;
    applyAnimationRef.current(activeAnimation);
  }, [activeAnimation]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !url) return;

    let disposed = false;
    setStatus('loading');

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 1, 0.01, 200);
    camera.position.set(2.4, 1.8, 3.2);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    } catch {
      setStatus('error');
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.04;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.domElement.style.display = 'block';
    container.appendChild(renderer.domElement);

    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    const envTexture = pmrem.fromScene(room, 0.04).texture;
    room.dispose();
    scene.environment = envTexture;
    scene.environmentIntensity = 0.5;

    const hemi = new THREE.HemisphereLight(0xffffff, 0x3b4252, 0.85);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xffffff, 2.3);
    keyLight.position.set(3.5, 6, 4.5);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 0.5;
    keyLight.shadow.camera.far = 24;
    keyLight.shadow.camera.left = -4;
    keyLight.shadow.camera.right = 4;
    keyLight.shadow.camera.top = 4;
    keyLight.shadow.camera.bottom = -4;
    keyLight.shadow.bias = -0.0004;
    keyLight.shadow.normalBias = 0.025;
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0x818cf8, 0.9);
    fillLight.position.set(-4, 2.5, -2);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xffffff, 0.85);
    rimLight.position.set(-1.5, 3, -5);
    scene.add(rimLight);

    const ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.ShadowMaterial({ opacity: 0.3 }));
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = 0;
    ground.receiveShadow = true;
    scene.add(ground);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.minDistance = 0.5;
    controls.maxDistance = 14;
    controls.maxPolarAngle = Math.PI * 0.54;
    controls.autoRotate = autoRotateRef.current;
    controls.autoRotateSpeed = 0.9;
    controls.target.set(0, 0.85, 0);
    controlsRef.current = controls;

    let modelRoot: THREE.Object3D | null = null;
    let mixer: THREE.AnimationMixer | null = null;
    let actions = new Map<string, THREE.AnimationAction>();
    let currentAction: THREE.AnimationAction | null = null;
    let defaultCameraPos = camera.position.clone();
    let defaultTarget = controls.target.clone();

    resetViewRef.current = () => {
      camera.position.copy(defaultCameraPos);
      controls.target.copy(defaultTarget);
      controls.update();
    };

    applyAnimationRef.current = (name?: string | null) => {
      if (!mixer || actions.size === 0) return;
      let target: THREE.AnimationAction | undefined;
      if (name) target = actions.get(name);
      if (!target) target = actions.values().next().value as THREE.AnimationAction | undefined;
      if (!target) return;
      if (target === currentAction) {
        if (!target.isRunning()) target.reset().play();
        return;
      }
      const previous = currentAction;
      target.reset().setEffectiveTimeScale(1).setEffectiveWeight(1).fadeIn(0.22).play();
      if (previous) previous.fadeOut(0.22);
      currentAction = target;
    };

    const resize = () => {
      const width = container.clientWidth;
      const height = container.clientHeight;
      if (!width || !height) return;
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(container);

    const loader = new GLTFLoader();
    loader.load(
      url,
      (gltf) => {
        if (disposed) {
          disposeObject(gltf.scene);
          return;
        }
        const root = gltf.scene;
        // VRM-origin characters face -Z by convention; rotate to face the camera (+Z).
        if (source === 'vrm-community') root.rotation.y += Math.PI;
        root.traverse((obj) => {
          const mesh = obj as THREE.Mesh;
          if (mesh.isMesh) {
            mesh.castShadow = true;
            mesh.receiveShadow = true;
            const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
            for (const material of materials) {
              const standard = material as THREE.MeshStandardMaterial;
              if (standard && typeof standard === 'object' && 'envMapIntensity' in standard) {
                standard.envMapIntensity = 0.85;
              }
            }
          }
        });

        scene.add(root);
        modelRoot = root;
        root.updateMatrixWorld(true);

        const rawBox = new THREE.Box3().setFromObject(root);
        const rawSize = rawBox.getSize(new THREE.Vector3());
        const maxDim = Math.max(rawSize.x, rawSize.y, rawSize.z, 0.001);
        const scale = 1.8 / maxDim;
        root.scale.setScalar(scale);
        root.updateMatrixWorld(true);

        const scaledBox = new THREE.Box3().setFromObject(root);
        const scaledCenter = scaledBox.getCenter(new THREE.Vector3());
        const scaledSize = scaledBox.getSize(new THREE.Vector3());
        root.position.x -= scaledCenter.x;
        root.position.z -= scaledCenter.z;
        root.position.y -= scaledBox.min.y;
        root.updateMatrixWorld(true);

        const height = Math.max(scaledSize.y, 0.2);
        const radius = Math.max(scaledSize.x, scaledSize.y, scaledSize.z) * 0.5;
        const fov = THREE.MathUtils.degToRad(camera.fov);
        const distance = Math.max(radius / Math.sin(fov / 2), radius * 1.9) * 1.22;

        controls.target.set(0, height * 0.48, 0);
        camera.position.set(distance * 0.58, height * 0.5 + distance * 0.24, distance * 0.86);
        camera.near = Math.max(distance / 120, 0.01);
        camera.far = distance * 24;
        camera.updateProjectionMatrix();
        controls.minDistance = distance * 0.32;
        controls.maxDistance = distance * 3.4;
        controls.update();

        const shadowSpan = Math.max(radius * 3.2, 1.6);
        keyLight.shadow.camera.left = -shadowSpan;
        keyLight.shadow.camera.right = shadowSpan;
        keyLight.shadow.camera.top = shadowSpan;
        keyLight.shadow.camera.bottom = -shadowSpan;
        keyLight.shadow.camera.far = distance * 6 + 10;
        keyLight.shadow.camera.updateProjectionMatrix();

        defaultCameraPos = camera.position.clone();
        defaultTarget = controls.target.clone();

        const clips = gltf.animations ?? [];
        if (clips.length > 0) {
          mixer = new THREE.AnimationMixer(root);
          actions = new Map();
          for (const clip of clips) {
            actions.set(clip.name || `clip_${actions.size}`, mixer.clipAction(clip));
          }
          applyAnimationRef.current(activeAnimationRef.current);
        }

        setStatus('ready');
        onLoadedRef.current?.({
          dimensions: {
            x: Number(rawSize.x.toFixed(3)),
            y: Number(rawSize.y.toFixed(3)),
            z: Number(rawSize.z.toFixed(3)),
          },
          animations: clips.map((clip, index) => clip.name || `clip_${index}`),
        });
      },
      undefined,
      () => {
        if (disposed) return;
        setStatus('error');
      },
    );

    let lastTime = performance.now();
    let raf = 0;
    const tick = () => {
      if (disposed) return;
      raf = requestAnimationFrame(tick);
      const now = performance.now();
      const delta = Math.min((now - lastTime) / 1000, 0.1);
      lastTime = now;
      if (mixer) mixer.update(delta);
      controls.update();
      renderer.render(scene, camera);
    };
    tick();

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      observer.disconnect();
      controlsRef.current = null;
      applyAnimationRef.current = () => undefined;
      resetViewRef.current = () => undefined;
      controls.dispose();
      if (mixer) {
        mixer.stopAllAction();
        mixer = null;
      }
      actions.clear();
      currentAction = null;
      if (modelRoot) {
        scene.remove(modelRoot);
        disposeObject(modelRoot);
        modelRoot = null;
      }
      ground.geometry.dispose();
      (ground.material as THREE.Material).dispose();
      envTexture.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentElement === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [url, source, retryKey]);

  return (
    <div className={cn('relative h-full w-full overflow-hidden', className)}>
      {/* Studio backdrop */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_75%_60%_at_50%_38%,rgba(129,140,248,0.16),transparent_62%),radial-gradient(ellipse_90%_70%_at_50%_100%,rgba(0,0,0,0.42),transparent_70%)]" />
      <div ref={containerRef} className="absolute inset-0" />

      {status === 'loading' ? (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 bg-canvas/40 text-ink-3 backdrop-blur-[1px]">
          <Loader2 size={18} className="animate-spin text-accent-soft" />
          <span className="text-[11.5px]">正在加载模型…</span>
        </div>
      ) : null}

      {status === 'error' ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2.5 bg-canvas/70 px-6 text-center backdrop-blur-[1px]">
          <TriangleAlert size={20} className="text-danger" />
          <div className="text-[12.5px] text-ink">模型加载失败</div>
          <div className="max-w-[260px] text-[11px] leading-relaxed text-ink-3">
            请确认素材服务已启动，或检查该 GLB 文件是否可访问。
          </div>
          <button
            type="button"
            onClick={() => setRetryKey((k) => k + 1)}
            className="mt-1 inline-flex h-7 items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 text-[11.5px] text-ink transition-colors hover:bg-card-2"
          >
            <RotateCcw size={12} />
            重新加载
          </button>
        </div>
      ) : null}

      {status === 'ready' ? (
        <>
          <button
            type="button"
            onClick={() => resetViewRef.current()}
            aria-label="重置视角"
            title="重置视角"
            className="absolute right-2.5 top-2.5 inline-flex h-7 w-7 items-center justify-center rounded-lg border border-hairline bg-card/70 text-ink-2 backdrop-blur-md transition-colors hover:bg-card hover:text-ink"
          >
            <RotateCcw size={13} />
          </button>
          <div className="pointer-events-none absolute bottom-2.5 left-1/2 -translate-x-1/2 rounded-full border border-hairline bg-card/65 px-2.5 py-1 text-[10.5px] text-ink-3 backdrop-blur-md">
            拖拽旋转 · 滚轮缩放
          </div>
        </>
      ) : null}
    </div>
  );
}
