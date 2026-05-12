/* ============================================
   QUANTEX AI — Three.js Deep Space Hero
   Apple/Linear-inspired dark premium 3D scene
   ============================================ */

function initHeroScene() {
  const container = document.getElementById('hero-3d');
  if (!container || typeof THREE === 'undefined') return;

  // ─── Scene setup ───
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x050810);
  scene.fog = new THREE.FogExp2(0x050810, 0.0008);

  const camera = new THREE.PerspectiveCamera(60, container.clientWidth / container.clientHeight, 0.1, 2000);
  camera.position.set(0, 0, 8);

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(container.clientWidth, container.clientHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  container.appendChild(renderer.domElement);

  // ─── Mouse tracking for parallax ───
  const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
  document.addEventListener('mousemove', (e) => {
    mouse.tx = (e.clientX / window.innerWidth - 0.5) * 2;
    mouse.ty = (e.clientY / window.innerHeight - 0.5) * 2;
  });

  // ─── Star field (2000 particles) ───
  const STAR_COUNT = 2000;
  const starPositions = new Float32Array(STAR_COUNT * 3);
  const starColors = new Float32Array(STAR_COUNT * 3);
  const starSizes = new Float32Array(STAR_COUNT);

  for (let i = 0; i < STAR_COUNT; i++) {
    const i3 = i * 3;
    // Distribute stars in a large sphere around the camera
    const radius = 50 + Math.random() * 500;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);

    starPositions[i3]     = radius * Math.sin(phi) * Math.cos(theta);
    starPositions[i3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
    starPositions[i3 + 2] = radius * Math.cos(phi);

    // White/blue tint stars
    const blueAmount = Math.random();
    if (blueAmount > 0.7) {
      // Blue-white stars
      starColors[i3]     = 0.6 + Math.random() * 0.2;
      starColors[i3 + 1] = 0.7 + Math.random() * 0.2;
      starColors[i3 + 2] = 1.0;
    } else {
      // Pure white stars
      const brightness = 0.7 + Math.random() * 0.3;
      starColors[i3]     = brightness;
      starColors[i3 + 1] = brightness;
      starColors[i3 + 2] = brightness + Math.random() * 0.1;
    }

    starSizes[i] = 0.5 + Math.random() * 2.5;
  }

  const starGeo = new THREE.BufferGeometry();
  starGeo.setAttribute('position', new THREE.BufferAttribute(starPositions, 3));
  starGeo.setAttribute('color', new THREE.BufferAttribute(starColors, 3));
  starGeo.setAttribute('size', new THREE.BufferAttribute(starSizes, 1));

  const starMat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio, 2) },
    },
    vertexShader: `
      attribute float size;
      attribute vec3 color;
      uniform float uTime;
      uniform float uPixelRatio;
      varying vec3 vColor;
      varying float vAlpha;

      void main() {
        vColor = color;
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        gl_Position = projectionMatrix * mvPos;
        gl_PointSize = size * uPixelRatio * (150.0 / -mvPos.z);
        gl_PointSize = max(gl_PointSize, 0.5);

        // Twinkle
        float twinkle = sin(uTime * (1.0 + size) + position.x * 10.0) * 0.3 + 0.7;
        vAlpha = twinkle * smoothstep(-600.0, -20.0, mvPos.z);
      }
    `,
    fragmentShader: `
      varying vec3 vColor;
      varying float vAlpha;

      void main() {
        float d = length(gl_PointCoord - 0.5);
        if (d > 0.5) discard;
        float glow = exp(-d * 6.0);
        gl_FragColor = vec4(vColor, glow * vAlpha);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexColors: true,
  });

  const stars = new THREE.Points(starGeo, starMat);
  scene.add(stars);

  // ─── Central Icosahedron sphere ───
  const icoGeo = new THREE.IcosahedronGeometry(3, 4);
  const icoMat = new THREE.MeshBasicMaterial({
    color: 0x0066ff,
    wireframe: true,
    transparent: true,
    opacity: 0.35,
  });
  const icosphere = new THREE.Mesh(icoGeo, icoMat);
  scene.add(icosphere);

  // Inner solid core for subtle depth
  const coreGeo = new THREE.IcosahedronGeometry(2.6, 3);
  const coreMat = new THREE.MeshBasicMaterial({
    color: 0x0033aa,
    wireframe: true,
    transparent: true,
    opacity: 0.08,
  });
  const core = new THREE.Mesh(coreGeo, coreMat);
  scene.add(core);

  // Outer glow shell
  const glowGeo = new THREE.IcosahedronGeometry(3.5, 3);
  const glowMat = new THREE.MeshBasicMaterial({
    color: 0x0066ff,
    wireframe: true,
    transparent: true,
    opacity: 0.06,
  });
  const glowShell = new THREE.Mesh(glowGeo, glowMat);
  scene.add(glowShell);

  // ─── Orbital ring around sphere ───
  const ringGeo = new THREE.TorusGeometry(4.5, 0.015, 8, 128);
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0x0066ff,
    transparent: true,
    opacity: 0.2,
  });
  const ring = new THREE.Mesh(ringGeo, ringMat);
  ring.rotation.x = Math.PI * 0.55;
  scene.add(ring);

  // Second ring
  const ring2 = new THREE.Mesh(
    new THREE.TorusGeometry(5.2, 0.01, 8, 128),
    new THREE.MeshBasicMaterial({ color: 0x0044cc, transparent: true, opacity: 0.1 })
  );
  ring2.rotation.x = Math.PI * 0.35;
  ring2.rotation.z = Math.PI * 0.2;
  scene.add(ring2);

  // ─── Small orbiting particles around sphere ───
  const ORBIT_COUNT = 80;
  const orbitPositions = new Float32Array(ORBIT_COUNT * 3);
  const orbitSizes = new Float32Array(ORBIT_COUNT);
  const orbitData = [];

  for (let i = 0; i < ORBIT_COUNT; i++) {
    const radius = 3.5 + Math.random() * 3;
    const angle = Math.random() * Math.PI * 2;
    const tilt = (Math.random() - 0.5) * 1.5;
    const speed = 0.1 + Math.random() * 0.3;
    orbitData.push({ radius, angle, tilt, speed });
    orbitSizes[i] = 1 + Math.random() * 3;
  }

  const orbitGeo = new THREE.BufferGeometry();
  orbitGeo.setAttribute('position', new THREE.BufferAttribute(orbitPositions, 3));
  orbitGeo.setAttribute('size', new THREE.BufferAttribute(orbitSizes, 1));

  const orbitMat = new THREE.ShaderMaterial({
    uniforms: {
      uPixelRatio: { value: Math.min(window.devicePixelRatio, 2) },
    },
    vertexShader: `
      attribute float size;
      uniform float uPixelRatio;
      varying float vAlpha;

      void main() {
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        gl_Position = projectionMatrix * mvPos;
        gl_PointSize = size * uPixelRatio * (80.0 / -mvPos.z);
        vAlpha = 0.6;
      }
    `,
    fragmentShader: `
      varying float vAlpha;

      void main() {
        float d = length(gl_PointCoord - 0.5);
        if (d > 0.5) discard;
        float glow = exp(-d * 5.0);
        gl_FragColor = vec4(0.2, 0.5, 1.0, glow * vAlpha);
      }
    `,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });

  const orbitParticles = new THREE.Points(orbitGeo, orbitMat);
  scene.add(orbitParticles);

  // ─── Resize ───
  function onResize() {
    const w = container.clientWidth;
    const h = container.clientHeight;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    starMat.uniforms.uPixelRatio.value = Math.min(window.devicePixelRatio, 2);
    orbitMat.uniforms.uPixelRatio.value = Math.min(window.devicePixelRatio, 2);
  }
  window.addEventListener('resize', onResize);

  // ─── Animation loop ───
  const clock = new THREE.Clock();

  function animate() {
    requestAnimationFrame(animate);
    const t = clock.getElapsedTime();

    // Smooth mouse parallax
    mouse.x += (mouse.tx - mouse.x) * 0.03;
    mouse.y += (mouse.ty - mouse.y) * 0.03;

    // Camera subtle tilt (max 0.05 rotation)
    camera.rotation.y = mouse.x * 0.05;
    camera.rotation.x = mouse.y * 0.05;

    // Sphere slow Y rotation
    icosphere.rotation.y += 0.001;
    icosphere.rotation.x = Math.sin(t * 0.1) * 0.1;

    // Inner core counter-rotate
    core.rotation.y -= 0.0008;
    core.rotation.z += 0.0003;

    // Glow shell breathe
    glowShell.rotation.y += 0.0005;
    const breathe = 1 + Math.sin(t * 0.5) * 0.03;
    glowShell.scale.setScalar(breathe);
    glowMat.opacity = 0.04 + Math.sin(t * 0.8) * 0.02;

    // Sphere pulse
    const pulse = 1 + Math.sin(t * 0.7) * 0.015;
    icosphere.scale.setScalar(pulse);
    icoMat.opacity = 0.3 + Math.sin(t * 0.5) * 0.05;

    // Ring rotation
    ring.rotation.z += 0.001;
    ring2.rotation.z -= 0.0008;

    // Stars slow drift
    stars.rotation.y += 0.00005;
    stars.rotation.x += 0.00002;
    starMat.uniforms.uTime.value = t;

    // Update orbiting particles
    const op = orbitGeo.attributes.position.array;
    for (let i = 0; i < ORBIT_COUNT; i++) {
      const d = orbitData[i];
      const a = d.angle + t * d.speed;
      const i3 = i * 3;
      op[i3]     = Math.cos(a) * d.radius;
      op[i3 + 1] = Math.sin(a * 0.7) * d.tilt;
      op[i3 + 2] = Math.sin(a) * d.radius;
    }
    orbitGeo.attributes.position.needsUpdate = true;

    renderer.render(scene, camera);
  }

  animate();
}
