"""Released 100DoH and EgoHOS adapters; original-frame pixel boxes, 0=L/1=R.

Use the upstream preprocessing/models rather than porting either network. GT is
never read here. EgoHOS retains its native hand/arm extent (no forearm class).
"""

import gc
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np


def handflow_selection(rows, source, overlap_threshold=.7):
    """Run released highest-confidence-per-side selection and opposite-side veto."""
    spec = importlib.util.spec_from_file_location('handflow_dual_conf', Path(source)/'utils/dual_conf.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    selected = []
    for frame in np.unique(rows[:, 0]):
        current = rows[rows[:, 0] == frame]
        for side in (0, 1):
            index = module.select_target_box_dual_conf(current[:, 6], current[:, 5], current[:, 1:5],
                                                       side, iou_thr=overlap_threshold)
            if index is not None:
                selected.append(current[index])
    return np.asarray(selected, dtype=float).reshape(-1, 8)


def segmentation_boxes(labels, probabilities, frame, minimum_area):
    """Largest 8-connected component per side, half-open xyxy pixel bounds.

    Confidence is mean assigned-class posterior inside that component; it is not
    calibrated against detector confidence. Empty/missing sides yield no row.
    """
    import cv2
    rows = []
    for side in (0, 1):
        count, components, stats, _ = cv2.connectedComponentsWithStats((labels == side+1).astype(np.uint8), connectivity=8)
        if count <= 1:
            continue
        component = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
        x, y, width, height, area = stats[component]
        if area < minimum_area:
            continue
        confidence = float(probabilities[side+1][components == component].mean())
        rows.append([frame, x, y, x+width, y+height, confidence, side, -1])
    return np.asarray(rows, dtype=float).reshape(-1, 8)


def load_100doh(settings):
    """Load the released three-class ResNet-101 detector and native box decoder."""
    import torch
    root = Path(settings['source']).resolve()
    sys.path[:0] = [str(root), str(root/'lib')]
    spec = importlib.util.spec_from_file_location('hundred_doh_demo', root/'demo.py')
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    from model.utils.config import cfg, cfg_from_file
    from model.faster_rcnn.resnet import resnet
    from model.rpn.bbox_transform import bbox_transform_inv, clip_boxes
    from model.roi_layers import nms

    cfg_from_file(str(root/'cfgs/res101.yml'))
    cfg.ANCHOR_SCALES, cfg.ANCHOR_RATIOS = [8, 16, 32, 64], [.5, 1, 2]
    cfg.CUDA, cfg.USE_GPU_NMS = True, True
    model = resnet(np.asarray(['__background__', 'targetobject', 'hand']), 101,
                   pretrained=False, class_agnostic=False)
    model.create_architecture()
    checkpoint = torch.load(settings['checkpoint'], map_location='cpu')
    model.load_state_dict(checkpoint['model'], strict=True)
    cfg.POOLING_MODE = checkpoint['pooling_mode']
    model.cuda().eval()
    means = torch.tensor(cfg.TRAIN.BBOX_NORMALIZE_MEANS, device='cuda')
    stds = torch.tensor(cfg.TRAIN.BBOX_NORMALIZE_STDS, device='cuda')

    @torch.no_grad()
    def predict(image, frame):
        blob, scales = demo._get_image_blob(image)
        if len(scales) != 1:
            raise ValueError('100DoH released inference requires one image scale')
        data = torch.from_numpy(blob).permute(0, 3, 1, 2).contiguous().cuda()
        info = torch.tensor([[blob.shape[1], blob.shape[2], scales[0]]], dtype=torch.float32, device='cuda')
        result = model(data, info, torch.zeros((1, 1, 5), device='cuda'),
                       torch.zeros(1, dtype=torch.long, device='cuda'), torch.zeros((1, 1, 5), device='cuda'))
        rois, probabilities, deltas = result[:3]
        right_probability = torch.sigmoid(result[-1][2][0]).squeeze(0).float()
        side = (right_probability > .5).float()
        side_confidence = torch.where(side.bool(), right_probability, 1-right_probability)
        if cfg.TEST.BBOX_REG:
            if cfg.TRAIN.BBOX_NORMALIZE_TARGETS_PRECOMPUTED:
                deltas = (deltas.reshape(-1, 4)*stds + means).reshape(1, -1, 12)
            boxes = clip_boxes(bbox_transform_inv(rois[:, :, 1:5], deltas, 1), info, 1)[0]
        else:
            boxes = rois[0, :, 1:5].repeat(1, 3)
        boxes = boxes[:, 8:12] / scales[0]
        scores = probabilities[0, :, 2]
        indices = torch.nonzero(scores > settings['confidence']).flatten()
        indices = indices[torch.argsort(scores[indices], descending=True)]
        indices = indices[nms(boxes[indices], scores[indices], cfg.TEST.NMS).flatten()]
        values = torch.cat((boxes[indices], scores[indices, None], side[indices], side_confidence[indices]), 1).cpu().numpy()
        valid = np.isfinite(values).all(1) & (values[:, 2] > values[:, 0]) & (values[:, 3] > values[:, 1])
        values = values[valid]
        rows = np.column_stack((np.full(len(values), frame), values[:, :6], np.full(len(values), -1)))
        return rows, values[:, 6]

    return predict, dict(test_scale=list(cfg.TEST.SCALES), maximum_size=cfg.TEST.MAX_SIZE,
                         nms_iou=cfg.TEST.NMS, pooling_mode=cfg.POOLING_MODE, precision='float32')


def run_100doh(video, images, destination, settings, frame_count):
    import cv2
    import torch
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    report = dict(status='running', video=str(Path(video).resolve()), method='100doh', settings=settings)
    try:
        if not torch.cuda.is_available():
            raise RuntimeError('100DoH inference requires host GPU access')
        torch.set_num_threads(4)
        cv2.setNumThreads(4)
        report['gpu_start'] = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_gpu_memory', '--format=csv,noheader'], text=True)
        tick = time.perf_counter()
        files = sorted(Path(images).glob('*.jpg'))
        if len(files) != frame_count:
            raise ValueError('100DoH requires the complete matched JPEG sequence')
        frames = [cv2.imread(str(path)) for path in files]
        report['decode_s'] = time.perf_counter()-tick
        tick = time.perf_counter()
        predict, resolved = load_100doh(settings)
        report.update(resolved=resolved, model_load_s=time.perf_counter()-tick)
        tick = time.perf_counter()
        predict(frames[0], 0)
        torch.cuda.synchronize()
        report['warmup_s'] = time.perf_counter()-tick
        torch.cuda.reset_peak_memory_stats()
        tick = time.perf_counter()
        rows, side_confidence = [], []
        for frame, image in enumerate(frames):
            current, confidence = predict(image, frame)
            rows.append(current)
            side_confidence.append(confidence)
        torch.cuda.synchronize()
        seconds = time.perf_counter()-tick
        rows = np.concatenate(rows)
        np.savez_compressed(destination/'detections.npz', raw=rows, output=rows,
                            side_confidence=np.concatenate(side_confidence), frame_index=np.arange(frame_count))
        report.update(status='completed', frame_count=frame_count, inference_s=seconds, inference_fps=frame_count/seconds,
                      detection_s=seconds, detection_fps=frame_count/seconds, association_s=0., association_fps=None,
                      peak_allocated_bytes=torch.cuda.max_memory_allocated())
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        report['total_wall_s'] = time.perf_counter()-start
        extraction = json.loads((Path(images).parent/'extraction.json').read_text())
        report['total_with_extraction_s'] = report['total_wall_s']+extraction['wall_time_s']
        (destination/'run.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def run_egohos(video, images, destination, settings, frame_count, *, objects=False, hand_source=None):
    """Run released full-precision hand model; optional contact/object cascade.

    Upstream reads auxiliary masks from directories next to the image directory.
    Symlinks preserve the matched JPEGs without copying or altering their pixels.
    Models are loaded one at a time. Object labels are first-order interacting
    objects, not an independently estimated motion mask.
    """
    import cv2
    import torch
    sys.path.insert(0, str(Path(settings['source']).resolve()/'mmsegmentation'))
    from mmseg.apis import init_segmentor, inference_segmentor

    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    report = dict(status='running', video=str(Path(video).resolve()), method='egohos', settings=settings, stages=[])
    try:
        if not torch.cuda.is_available():
            raise RuntimeError('EgoHOS inference requires host GPU access')
        torch.set_num_threads(4)
        cv2.setNumThreads(4)
        report['gpu_start'] = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_gpu_memory', '--format=csv,noheader'], text=True)
        (destination/'images').symlink_to(Path(images).resolve(), target_is_directory=True)
        files = sorted((destination/'images').glob('*.jpg'))
        if len(files) != frame_count:
            raise ValueError('EgoHOS requires the complete matched JPEG sequence')
        stages = ['hands', 'contact', 'objects'] if objects else ['hands']
        rows = []
        if hand_source is not None:
            if not objects:
                raise ValueError('Reusing hand masks is only supported for the contact/object cascade')
            source = Path(hand_source).resolve()
            previous = json.loads((source/'run.json').read_text())
            if (previous['status'] != 'completed' or previous['frame_count'] != frame_count
                    or previous['settings']['models']['hands'] != settings['models']['hands']
                    or Path(previous['video']).resolve() != Path(video).resolve()):
                raise ValueError('Cached EgoHOS hand masks differ in source, checkpoint or frame count')
            names = [p.name for p in sorted((source/'pred_twohands').glob('*.png'))]
            if names != [p.stem+'.png' for p in files]:
                raise ValueError('Cached EgoHOS hands do not match the current image indices')
            (destination/'pred_twohands').symlink_to(source/'pred_twohands', target_is_directory=True)
            with np.load(source/'detections.npz') as data:
                rows.append(data['raw'])
            stages = ['contact', 'objects']
            report['reused_hand_source'] = str(source)
            report['reused_hand_inference_s'] = previous['inference_s']
            report['reused_hand_total_wall_s'] = previous['total_wall_s']
        for stage in stages:
            spec = settings['models'][stage]
            target = destination/spec['output_directory']
            target.mkdir()
            tick = time.perf_counter()
            model = init_segmentor(str(Path(spec['config']).resolve()), None, device='cpu')
            checkpoint = torch.load(spec['checkpoint'], map_location='cpu')
            model.load_state_dict(checkpoint['state_dict'], strict=True)
            del checkpoint
            model.cuda().eval()
            stage_report = dict(stage=stage, model_load_s=time.perf_counter()-tick,
                                additional_channel=model.cfg.additional_channel,
                                test_pipeline=str(model.cfg.data.test.pipeline))
            # Preserve upstream hard labels and read its full-resolution posterior
            # for a meaningful box confidence without another network evaluation.
            posterior = []
            original_inference = model.inference
            def capture(*args, **kwargs):
                result = original_inference(*args, **kwargs)
                posterior[:] = [result[0].detach().cpu().numpy()]
                return result
            if stage == 'hands':
                model.inference = capture
            tick = time.perf_counter()
            inference_segmentor(model, str(files[0]))
            torch.cuda.synchronize()
            stage_report['warmup_s'] = time.perf_counter()-tick
            torch.cuda.reset_peak_memory_stats()
            tick = time.perf_counter()
            for frame, path in enumerate(files):
                labels = inference_segmentor(model, str(path))[0].astype(np.uint8)
                if stage == 'hands':
                    rows.append(segmentation_boxes(labels, posterior[0], frame, settings['minimum_component_area_px']))
                if not cv2.imwrite(str(target/(path.stem+'.png')), labels):
                    raise OSError(f'Could not save EgoHOS labels for {path}')
            torch.cuda.synchronize()
            stage_report.update(inference_s=time.perf_counter()-tick, peak_allocated_bytes=torch.cuda.max_memory_allocated())
            report['stages'].append(stage_report)
            del model, original_inference
            gc.collect()
            torch.cuda.empty_cache()
        rows = np.concatenate(rows)
        np.savez_compressed(destination/'detections.npz', raw=rows, output=rows, frame_index=np.arange(frame_count))
        seconds = sum(s['inference_s'] for s in report['stages'])
        report.update(status='completed', frame_count=frame_count, inference_s=seconds, inference_fps=frame_count/seconds,
                      detection_s=seconds, detection_fps=frame_count/seconds, association_s=0., association_fps=None,
                      model_load_s=sum(s['model_load_s'] for s in report['stages']),
                      warmup_s=sum(s['warmup_s'] for s in report['stages']), decode_s=0.,
                      timing_note='Inference includes upstream JPEG reads, full-resolution posterior transfer, box extraction and label PNG writes.',
                      peak_allocated_bytes=max(s['peak_allocated_bytes'] for s in report['stages']))
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        report['total_wall_s'] = time.perf_counter()-start
        extraction = json.loads((Path(images).parent/'extraction.json').read_text())
        report['total_with_extraction_s'] = report['total_wall_s']+extraction['wall_time_s']
        (destination/'run.json').write_text(json.dumps(report, indent=2)+'\n')
    return report
