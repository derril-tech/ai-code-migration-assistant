import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn, OneToMany } from 'typeorm';
import { Project } from './project.entity';
import { Snapshot } from './snapshot.entity';
import { Metric } from './metric.entity';

@Entity('builds')
export class Build {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ name: 'snapshot_id', type: 'uuid' })
    snapshotId: string;

    @Column({ type: 'text' })
    image: string;

    @Column({ type: 'text' })
    status: string;

    @Column({ type: 'text', name: 'logs_s3' })
    logsS3: string;

    @Column({ type: 'timestamp', name: 'started_at' })
    startedAt: Date;

    @Column({ type: 'timestamp', name: 'finished_at' })
    finishedAt: Date;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Project)
    @JoinColumn({ name: 'project_id' })
    project: Project;

    @ManyToOne(() => Snapshot, snapshot => snapshot.builds)
    @JoinColumn({ name: 'snapshot_id' })
    snapshot: Snapshot;

    @OneToMany(() => Metric, metric => metric.build)
    metrics: Metric[];
}
