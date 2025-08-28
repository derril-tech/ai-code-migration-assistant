import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn } from 'typeorm';
import { Project } from './project.entity';

@Entity('exports')
export class Export {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ type: 'text' })
    kind: string;

    @Column({ type: 'text', name: 's3_key' })
    s3Key: string;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Project, project => project.exports)
    @JoinColumn({ name: 'project_id' })
    project: Project;
}
