import { Entity, Column, PrimaryGeneratedColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Build } from './build.entity';

@Entity('metrics')
export class Metric {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'build_id', type: 'uuid' })
    buildId: string;

    @Column({ type: 'text' })
    name: string;

    @Column({ type: 'numeric' })
    value: number;

    @Column({ type: 'text' })
    unit: string;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Build, build => build.metrics)
    @JoinColumn({ name: 'build_id' })
    build: Build;
}
